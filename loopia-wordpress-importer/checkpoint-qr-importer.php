<?php
/**
 * Checkpoint QR Export Importer
 * 
 * Plugin Name: Checkpoint QR Importer
 * Description: Imports check-in data from CSV/HTML files exported via SFTP by Checkpoint QR
 * Version: 1.0
 * Author: Checkpoint QR
 * 
 * Place this file in: /wp-content/plugins/checkpoint-qr-importer/
 * Activate from WordPress Admin → Plugins
 * Configure from WordPress Admin → Settings → Checkpoint QR Importer
 */

if (!defined('ABSPATH')) {
    exit;
}

// Plugin constants
define('CQI_VERSION', '1.0');
define('CQI_PLUGIN_DIR', plugin_dir_path(__FILE__));
define('CQI_PLUGIN_URL', plugin_dir_url(__FILE__));

/**
 * Activation hook - create options table
 */
function cqi_activate() {
    $option = get_option('cqi_settings');
    if (!$option) {
        add_option('cqi_settings', array(
            'enabled' => 1,
            'export_folder' => '/public_html/checkpoint_exports',
            'post_status' => 'draft',
            'auto_import' => 1,
            'cleanup_after_import' => 1,
            'last_import' => '',
            'imported_files' => array()
        ));
    }
}
register_activation_hook(__FILE__, 'cqi_activate');

/**
 * Deactivation hook - remove cron job
 */
function cqi_deactivate() {
    wp_clear_scheduled_hook('cqi_import_cron');
}
register_deactivation_hook(__FILE__, 'cqi_deactivate');

/**
 * Schedule cron job
 */
function cqi_schedule_cron() {
    if (!wp_next_scheduled('cqi_import_cron')) {
        wp_schedule_event(time(), 'hourly', 'cqi_import_cron');
    }
}
add_action('wp', 'cqi_schedule_cron');

/**
 * Cron handler - check for new files and import
 */
function cqi_cron_handler() {
    $settings = get_option('cqi_settings');
    if (!$settings['enabled']) {
        return;
    }
    
    cqi_import_files();
}
add_action('cqi_import_cron', 'cqi_cron_handler');

/**
 * Manual import from admin page
 */
function cqi_manual_import() {
    if (!current_user_can('manage_options')) {
        wp_die(__('You do not have permission to access this page.'));
    }
    
    if (isset($_GET['import']) && isset($_GET['_wpnonce'])) {
        if (!wp_verify_nonce($_GET['_wpnonce'], 'cqi_import')) {
            wp_die(__('Security check failed'));
        }
        
        $result = cqi_import_files();
        
        if ($result['success']) {
            $message = '<div class="notice notice-success is-dismissible"><p>';
            $message .= sprintf(__('Successfully imported %d file(s). Created %d new post(s).'), $result['files'], $result['posts']);
            if (!empty($result['errors'])) {
                $message .= '<br>' . implode('<br>', $result['errors']);
            }
            $message .= '</p></div>';
            echo $message;
        } else {
            $message = '<div class="notice notice-error is-dismissible"><p>';
            $message .= __('Import failed: ') . esc_html($result['message']);
            $message .= '</p></div>';
            echo $message;
        }
    }
    
    // Redirect back to settings page
    wp_safe_redirect(admin_url('options-general.php?page=cqi-importer'));
    exit;
}
add_action('admin_post_cqi_import', 'cqi_manual_import');

/**
 * Core import logic
 */
function cqi_import_files() {
    $settings = get_option('cqi_settings');
    $folder = $settings['export_folder'];
    $imported = $settings['imported_files'] ?? array();
    
    // Get absolute path
    $absolute_path = ABSPATH . $folder;
    if (strpos($folder, '/') !== 0) {
        $absolute_path = ABSPATH . $folder;
    }
    
    if (!is_dir($absolute_path)) {
        return array('success' => false, 'message' => "Folder not found: {$folder}");
    }
    
    $files = glob($absolute_path . '/checkpoint_*.csv');
    $files = array_merge($files, glob($absolute_path . '/checkpoint_*.html'));
    $files = array_unique($files);
    sort($files);
    
    $files_imported = 0;
    $posts_created = 0;
    $errors = array();
    
    foreach ($files as $file) {
        $filename = basename($file);
        
        // Skip already imported files
        if (in_array($filename, $imported)) {
            continue;
        }
        
        if (strpos($filename, '.csv') !== false) {
            $result = cqi_import_csv($file, $filename, $settings);
        } else if (strpos($filename, '.html') !== false) {
            $result = cqi_import_html($file, $filename, $settings);
        }
        
        if ($result['success']) {
            $files_imported++;
            $posts_created += $result['posts_created'];
            $imported[] = $filename;
            
            // Cleanup if enabled
            if ($settings['cleanup_after_import']) {
                unlink($file);
            }
        } else {
            $errors[] = "{$filename}: {$result['message']}";
        }
    }
    
    // Update settings
    $settings['imported_files'] = $imported;
    $settings['last_import'] = current_time('mysql');
    update_option('cqi_settings', $settings);
    
    return array(
        'success' => true,
        'files' => $files_imported,
        'posts' => $posts_created,
        'errors' => $errors
    );
}

/**
 * Import CSV file and create WordPress post
 */
function cqi_import_csv($file, $filename, $settings) {
    if (!($handle = fopen($file, 'r'))) {
        return array('success' => false, 'message' => 'Cannot open file');
    }
    
    // Read header
    $headers = fgetcsv($handle);
    if (!$headers) {
        fclose($handle);
        return array('success' => false, 'message' => 'Empty file');
    }
    
    $rows = array();
    while (($row = fgetcsv($handle)) !== false) {
        $rows[] = array_combine($headers, $row);
    }
    fclose($handle);
    
    if (empty($rows)) {
        return array('success' => false, 'message' => 'No data in file');
    }
    
    // Build post content
    $content = cqi_build_table_html($rows, $headers);
    $timestamp = str_replace(array('checkpoint_', '.csv'), '', $filename);
    $title = sprintf('Checkpoint Report - %s', $timestamp);
    
    // Check for duplicate
    $existing = get_page_by_title($title, OBJECT, 'post');
    if ($existing) {
        return array('success' => false, 'message' => 'Post already exists');
    }
    
    // Create post
    $post_id = wp_insert_post(array(
        'post_title' => $title,
        'post_content' => $content,
        'post_status' => $settings['post_status'],
        'post_author' => 1
    ));
    
    if (is_wp_error($post_id)) {
        return array('success' => false, 'message' => $post_id->get_error_message());
    }
    
    // Add metadata
    update_post_meta($post_id, 'cqi_source_file', $filename);
    update_post_meta($post_id, 'cqi_imported_at', current_time('mysql'));
    update_post_meta($post_id, 'cqi_checkin_count', count($rows));
    
    return array('success' => true, 'posts_created' => 1);
}

/**
 * Import HTML file and create WordPress post
 */
function cqi_import_html($file, $filename, $settings) {
    $content = file_get_contents($file);
    if (!$content) {
        return array('success' => false, 'message' => 'Cannot read file');
    }
    
    // Extract table content
    preg_match('/<table>.*?<\/table>/s', $content, $table_matches);
    if (!$table_matches) {
        return array('success' => false, 'message' => 'No table found in HTML');
    }
    
    $timestamp = str_replace(array('checkpoint_', '.html'), '', $filename);
    $title = sprintf('Checkpoint Report - %s', $timestamp);
    
    // Check for duplicate
    $existing = get_page_by_title($title, OBJECT, 'post');
    if ($existing) {
        return array('success' => false, 'message' => 'Post already exists');
    }
    
    // Clean HTML for WordPress
    $clean_content = wp_kses_post($content);
    
    // Create post
    $post_id = wp_insert_post(array(
        'post_title' => $title,
        'post_content' => $clean_content,
        'post_status' => $settings['post_status'],
        'post_author' => 1
    ));
    
    if (is_wp_error($post_id)) {
        return array('success' => false, 'message' => $post_id->get_error_message());
    }
    
    // Add metadata
    update_post_meta($post_id, 'cqi_source_file', $filename);
    update_post_meta($post_id, 'cqi_imported_at', current_time('mysql'));
    
    return array('success' => true, 'posts_created' => 1);
}

/**
 * Build HTML table from CSV data
 */
function cqi_build_table_html($rows, $headers) {
    $content = "<h2>Checkpoint Report</h2>\n";
    $content .= "<p><strong>Total Check-ins:</strong> " . count($rows) . "</p>\n";
    $content .= "<table class='wp-list-table widefat fixed striped'>\n";
    $content .= "<thead><tr>\n";
    
    foreach ($headers as $header) {
        $content .= "<th>" . esc_html($header) . "</th>\n";
    }
    $content .= "</tr></thead>\n<tbody>\n";
    
    foreach ($rows as $row) {
        $content .= "<tr>\n";
        foreach ($headers as $header) {
            $value = isset($row[$header]) ? esc_html($row[$header]) : '-';
            $content .= "<td>{$value}</td>\n";
        }
        $content .= "</tr>\n";
    }
    
    $content .= "</tbody></table>\n";
    return $content;
}

/**
 * Admin menu
 */
function cqi_add_admin_menu() {
    add_options_page(
        'Checkpoint QR Importer',
        'Checkpoint QR Importer',
        'manage_options',
        'cqi-importer',
        'cqi_settings_page'
    );
}
add_action('admin_menu', 'cqi_add_admin_menu');

/**
 * Settings page
 */
function cqi_settings_page() {
    $settings = get_option('cqi_settings');
    $nonce = wp_create_nonce('cqi_import');
    ?>
    <div class="wrap">
        <h1>Checkpoint QR Importer</h1>
        
        <form method="post" action="options.php">
            <?php settings_fields('cqi_settings_group'); ?>
            <table class="form-table">
                <tr>
                    <th scope="row"><?php _e('Enable Importer'); ?></th>
                    <td>
                        <label>
                            <input type="checkbox" name="cqi_settings[enabled]" value="1" 
                                   <?php checked($settings['enabled'], 1); ?>>
                            <?php _e('Enable automatic file import'); ?>
                        </label>
                    </td>
                </tr>
                <tr>
                    <th scope="row"><?php _e('Export Folder Path'); ?></th>
                    <td>
                        <input type="text" name="cqi_settings[export_folder]" value="<?php echo esc_attr($settings['export_folder']); ?>" 
                               class="regular-text" placeholder="/public_html/checkpoint_exports">
                        <p class="description"><?php _e('Relative to WordPress root or absolute path. Where SFTP uploads files.'); ?></p>
                    </td>
                </tr>
                <tr>
                    <th scope="row"><?php _e('Post Status'); ?></th>
                    <td>
                        <select name="cqi_settings[post_status]">
                            <option value="draft" <?php selected($settings['post_status'], 'draft'); ?>><?php _e('Draft'); ?></option>
                            <option value="publish" <?php selected($settings['post_status'], 'publish'); ?>><?php _e('Publish'); ?></option>
                        </select>
                        <p class="description"><?php _e('Whether imported posts should be published immediately or saved as drafts.'); ?></p>
                    </td>
                </tr>
                <tr>
                    <th scope="row"><?php _e('Auto Import (wp-cron)'); ?></th>
                    <td>
                        <label>
                            <input type="checkbox" name="cqi_settings[auto_import]" value="1" 
                                   <?php checked($settings['auto_import'], 1); ?>>
                            <?php _e('Check for new files hourly via wp-cron'); ?>
                        </label>
                    </td>
                </tr>
                <tr>
                    <th scope="row"><?php _e('Cleanup after Import'); ?></th>
                    <td>
                        <label>
                            <input type="checkbox" name="cqi_settings[cleanup_after_import]" value="1" 
                                   <?php checked($settings['cleanup_after_import'], 1); ?>>
                            <?php _e('Delete imported files from server'); ?>
                        </label>
                    </td>
                </tr>
            </table>
            <?php submit_button(); ?>
        </form>
        
        <hr>
        
        <h2><?php _e('Manual Import'); ?></h2>
        <p><?php _e('Click to immediately check for new export files and import them.'); ?></p>
        <a href="<?php echo esc_url(admin_url('admin-post.php?action=cqi_import&_wpnonce=' . $nonce)); ?>" 
           class="button button-primary"><?php _e('📥 Import Now'); ?></a>
        
        <hr>
        
        <h2><?php _e('Status'); ?></h2>
        <table class="widefat">
            <tr>
                <th><?php _e('Last Import'); ?></th>
                <td><?php echo $settings['last_import'] ?: 'Never'; ?></td>
            </tr>
            <tr>
                <th><?php _e('Files Imported'); ?></th>
                <td><?php echo count($settings['imported_files'] ?? array()); ?></td>
            </tr>
        </table>
        
        <?php if (!empty($settings['imported_files'])): ?>
        <h3><?php _e('Imported Files'); ?></h3>
        <table class="widefat">
            <thead>
                <tr><th><?php _e('Filename'); ?></th></tr>
            </thead>
            <tbody>
                <?php foreach ($settings['imported_files'] as $file): ?>
                <tr><td><?php echo esc_html($file); ?></td></tr>
                <?php endforeach; ?>
            </tbody>
        </table>
        <?php endif; ?>
    </div>
    <?php
}

/**
 * Register settings
 */
function cqi_register_settings() {
    register_setting('cqi_settings_group', 'cqi_settings', array(
        'sanitize_callback' => 'cqi_sanitize_settings'
    ));
}
add_action('admin_init', 'cqi_register_settings');

/**
 * Sanitize settings
 */
function cqi_sanitize_settings($input) {
    $sanitized = array();
    $sanitized['enabled'] = !empty($input['enabled']) ? 1 : 0;
    $sanitized['export_folder'] = sanitize_text_field($input['export_folder'] ?? '/public_html/checkpoint_exports');
    $sanitized['post_status'] = in_array($input['post_status'] ?? 'draft', array('draft', 'publish')) ? $input['post_status'] : 'draft';
    $sanitized['auto_import'] = !empty($input['auto_import']) ? 1 : 0;
    $sanitized['cleanup_after_import'] = !empty($input['cleanup_after_import']) ? 1 : 0;
    $sanitized['last_import'] = $input['last_import'] ?? '';
    $sanitized['imported_files'] = $input['imported_files'] ?? array();
    
    return $sanitized;
}

/**
 * Admin notice for setup
 */
function cqi_admin_notice() {
    if (!current_user_can('manage_options')) {
        return;
    }
    
    $settings = get_option('cqi_settings');
    if (!$settings || empty($settings['export_folder'])) {
        echo '<div class="notice notice-info is-dismissible">';
        echo '<p>';
        echo sprintf(__('Configure the <a href="%s">Checkpoint QR Importer</a> to automatically import export files.'), 
                     admin_url('options-general.php?page=cqi-importer'));
        echo '</p>';
        echo '</div>';
    }
}
add_action('admin_notices', 'cqi_admin_notice');
