<?php
$baseDir = "/var/www/html/python-automation";
$testDir = "$baseDir/test";
$venvPython = "$baseDir/venv/bin/python";
$script = "$baseDir/watermark.py";
$config = "$baseDir/config.ini";

$result = null;
$originalFile = null;
$watermarkedFile = null;
$error = null;

if ($_SERVER["REQUEST_METHOD"] === "POST" && isset($_FILES["image"])) {
    $allowed = array("jpg", "jpeg", "png", "webp", "bmp");
    $ext = strtolower(pathinfo($_FILES["image"]["name"], PATHINFO_EXTENSION));

    if (!in_array($ext, $allowed, true)) {
        $error = "Unsupported file type: $ext. Use JPG, PNG, or WEBP.";
    } elseif ($_FILES["image"]["size"] > 10 * 1024 * 1024) {
        $error = "File too large. Max 10MB.";
    } else {
        $safeName = "uploaded_" . time() . "." . $ext;
        $origPath = "$testDir/originals/$safeName";
        $wmPath = "$testDir/watermarked/$safeName";

        @mkdir("$testDir/originals", 0755, true);
        @mkdir("$testDir/watermarked", 0755, true);

        if (move_uploaded_file($_FILES["image"]["tmp_name"], $origPath)) {
            copy($origPath, $wmPath);

            $cmd = sprintf(
                "%s %s --config %s --image %s 2>&1",
                escapeshellcmd($venvPython),
                escapeshellarg($script),
                escapeshellarg($config),
                escapeshellarg($wmPath)
            );
            $output = array();
            $exitCode = -1;
            exec($cmd, $output, $exitCode);

            if ($exitCode === 0) {
                $originalFile = "originals/$safeName";
                $watermarkedFile = "watermarked/$safeName";
                $origSize = filesize($origPath);
                $wmSize = filesize($wmPath);
                $result = array(
                    "status" => "success",
                    "orig_size" => round($origSize / 1024, 1),
                    "wm_size" => round($wmSize / 1024, 1),
                    "output" => implode("\n", $output)
                );
            } else {
                $error = "Watermark failed (exit $exitCode): " . implode("\n", $output);
            }
        } else {
            $error = "Failed to save uploaded file.";
        }
    }
}
?>
<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>Watermark Demo - Upload and Test</title>
    <style>
        * { margin: 0; padding: 0; box-sizing: border-box; }
        body { font-family: "Segoe UI", Arial, sans-serif; background: #0f0f23; color: #fff; min-height: 100vh; }
        .header { background: linear-gradient(135deg, #1a1a3e, #e94560); padding: 30px; text-align: center; }
        .header h1 { font-size: 28px; margin-bottom: 5px; }
        .header p { color: rgba(255,255,255,0.7); font-size: 14px; }
        .main { max-width: 1100px; margin: 30px auto; padding: 0 20px; }
        .upload-card { background: #16213e; border-radius: 16px; padding: 40px; text-align: center; border: 2px dashed #333; margin-bottom: 30px; transition: border-color 0.3s; }
        .upload-card:hover { border-color: #e94560; }
        .upload-card input[type="file"] { display: none; }
        .upload-card label { display: inline-block; background: #e94560; color: #fff; padding: 14px 36px; border-radius: 8px; cursor: pointer; font-size: 16px; font-weight: bold; transition: background 0.3s; }
        .upload-card label:hover { background: #c73e54; }
        .upload-card .hint { color: #666; margin-top: 12px; font-size: 13px; }
        .upload-card .filename { color: #e94560; margin-top: 10px; font-size: 14px; }
        .btn-submit { display: inline-block; background: #0f3460; color: #fff; padding: 14px 40px; border: none; border-radius: 8px; font-size: 16px; font-weight: bold; cursor: pointer; margin-top: 15px; transition: background 0.3s; }
        .btn-submit:hover { background: #1a4a8a; }
        .comparison { display: flex; gap: 24px; flex-wrap: wrap; justify-content: center; }
        .img-card { background: #16213e; border-radius: 12px; padding: 16px; flex: 1; min-width: 300px; max-width: 520px; }
        .img-card h3 { margin-bottom: 12px; font-size: 16px; display: flex; align-items: center; gap: 8px; }
        .img-card img { width: 100%; border-radius: 8px; border: 2px solid #222; }
        .tag { display: inline-block; padding: 3px 12px; border-radius: 20px; font-size: 12px; font-weight: bold; }
        .tag-orig { background: #333; color: #aaa; }
        .tag-wm { background: #e94560; color: #fff; }
        .stats { margin-top: 10px; display: flex; gap: 10px; justify-content: center; }
        .stat { background: #0f0f23; padding: 6px 14px; border-radius: 8px; font-size: 13px; color: #aaa; }
        .stat b { color: #e94560; }
        .error { background: #5c1a1a; border: 1px solid #e94560; padding: 15px; border-radius: 8px; margin-bottom: 20px; color: #ff8a8a; }
        .success-msg { background: #1a3d2e; border: 1px solid #2ecc71; padding: 15px; border-radius: 8px; margin-bottom: 20px; color: #6dff9e; text-align: center; }
        .log { background: #0a0a1a; padding: 12px; border-radius: 8px; margin-top: 20px; font-family: monospace; font-size: 12px; color: #888; white-space: pre-wrap; text-align: left; }
    </style>
</head>
<body>
    <div class="header">
        <h1>&#128248; Watermark Demo</h1>
        <p>Upload an image and see the watermark applied instantly</p>
    </div>
    <div class="main">
        <?php if ($error): ?>
            <div class="error">&#9888; <?php echo htmlspecialchars($error); ?></div>
        <?php endif; ?>

        <form method="POST" enctype="multipart/form-data">
            <div class="upload-card" id="dropzone">
                <label for="imageInput">&#128194; Choose Image to Watermark</label>
                <input type="file" name="image" id="imageInput" accept=".jpg,.jpeg,.png,.webp,.bmp" required>
                <div class="filename" id="fileName"></div>
                <div class="hint">Supports JPG, PNG, WEBP, BMP &bull; Max 10 MB</div>
                <br>
                <button type="submit" class="btn-submit">&#9889; Apply Watermark</button>
            </div>
        </form>

        <?php if ($result && $result["status"] === "success"): ?>
            <div class="success-msg">
                &#9989; Watermark applied successfully!
            </div>
            <div class="comparison">
                <div class="img-card">
                    <h3><span class="tag tag-orig">ORIGINAL</span> Before</h3>
                    <img src="<?php echo htmlspecialchars($originalFile); ?>" alt="Original">
                    <div class="stats"><div class="stat">Size: <b><?php echo $result["orig_size"]; ?> KB</b></div></div>
                </div>
                <div class="img-card">
                    <h3><span class="tag tag-wm">WATERMARKED</span> After</h3>
                    <img src="<?php echo htmlspecialchars($watermarkedFile); ?>" alt="Watermarked">
                    <div class="stats"><div class="stat">Size: <b><?php echo $result["wm_size"]; ?> KB</b></div></div>
                </div>
            </div>
            <div class="log">Script output:
<?php echo htmlspecialchars($result["output"]); ?></div>
        <?php endif; ?>
    </div>
    <script>
        document.getElementById("imageInput").addEventListener("change", function() {
            var name = this.files[0] ? this.files[0].name : "";
            document.getElementById("fileName").textContent = name ? "Selected: " + name : "";
        });
    </script>
</body>
</html>
