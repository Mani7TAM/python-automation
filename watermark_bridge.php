<?php
/**
 * watermark_bridge.php
 * ====================
 * Drop this file into your PHP application and call
 *   watermark_image('/absolute/path/to/uploaded/image.jpg')
 * right after a successful upload to watermark the file immediately.
 *
 * Alternatively, include this file as a standalone endpoint:
 *   POST /watermark_bridge.php   with  { "image": "/path/to/file.jpg" }
 *
 * Requirements:
 *   - Python 3 + Pillow installed on the server
 *   - watermark.py and config.ini deployed (paths configured below)
 */

// ── Configuration ────────────────────────────────────────────
define('WATERMARK_SCRIPT', '/opt/watermark/watermark.py');
define('WATERMARK_CONFIG', '/opt/watermark/config.ini');
define('PYTHON_BIN',       '/usr/bin/python3');
// ─────────────────────────────────────────────────────────────

/**
 * Apply watermark to a single image file.
 *
 * @param  string $imagePath  Absolute path to the image on disk.
 * @return array  ['success' => bool, 'output' => string, 'return_code' => int]
 */
function watermark_image(string $imagePath): array
{
    // Validate that the path is an existing file and looks like an image
    $imagePath = realpath($imagePath);
    if ($imagePath === false || !is_file($imagePath)) {
        return [
            'success'     => false,
            'output'      => 'File not found: ' . $imagePath,
            'return_code' => -1,
        ];
    }

    $allowed = ['jpg', 'jpeg', 'png', 'bmp', 'tiff', 'webp'];
    $ext = strtolower(pathinfo($imagePath, PATHINFO_EXTENSION));
    if (!in_array($ext, $allowed, true)) {
        return [
            'success'     => false,
            'output'      => 'Unsupported file type: ' . $ext,
            'return_code' => -1,
        ];
    }

    $cmd = sprintf(
        '%s %s --config %s --image %s 2>&1',
        escapeshellcmd(PYTHON_BIN),
        escapeshellarg(WATERMARK_SCRIPT),
        escapeshellarg(WATERMARK_CONFIG),
        escapeshellarg($imagePath)
    );

    $output     = '';
    $returnCode = -1;
    exec($cmd, $outputLines, $returnCode);
    $output = implode("\n", $outputLines);

    return [
        'success'     => ($returnCode === 0),
        'output'      => $output,
        'return_code' => $returnCode,
    ];
}

// ── Standalone endpoint mode ─────────────────────────────────
// If called directly via HTTP POST, read JSON body and process.
if (php_sapi_name() !== 'cli' && $_SERVER['REQUEST_METHOD'] === 'POST') {
    header('Content-Type: application/json');

    $input = json_decode(file_get_contents('php://input'), true);
    if (empty($input['image'])) {
        http_response_code(400);
        echo json_encode(['error' => 'Missing "image" field in request body.']);
        exit;
    }

    $result = watermark_image($input['image']);
    http_response_code($result['success'] ? 200 : 500);
    echo json_encode($result);
    exit;
}
