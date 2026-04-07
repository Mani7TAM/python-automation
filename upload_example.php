<?php
/**
 * upload_example.php
 * ==================
 * Minimal example showing how to call watermark_bridge.php
 * immediately after a file upload in your existing PHP code.
 *
 * Integrate the highlighted section into your own upload handler.
 */

require_once __DIR__ . '/watermark_bridge.php';

// ---------- Your existing upload logic ----------
$uploadDir  = '/var/www/html/uploads/';

if ($_SERVER['REQUEST_METHOD'] === 'POST' && isset($_FILES['photo'])) {
    $tmpName  = $_FILES['photo']['tmp_name'];
    $origName = basename($_FILES['photo']['name']);
    $destPath = $uploadDir . $origName;

    if (move_uploaded_file($tmpName, $destPath)) {
        // >>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>
        // WATERMARK INTEGRATION – add these 4 lines
        $wm = watermark_image($destPath);
        if (!$wm['success']) {
            error_log('Watermark failed for ' . $destPath . ': ' . $wm['output']);
        }
        // <<<<<<<<<<<<<<<<<<<<<<<<<<<<<<<<<<<<<<<<<<<

        echo json_encode(['status' => 'ok', 'file' => $origName]);
    } else {
        http_response_code(500);
        echo json_encode(['status' => 'error', 'message' => 'Upload failed.']);
    }
}
