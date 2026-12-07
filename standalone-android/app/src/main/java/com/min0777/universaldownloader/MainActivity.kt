// OmniDL - Local Android Media Downloader
// Copyright (C) 2026 qaqmin <https://github.com/qaqmin/OmniDL>
// Licensed under GNU AGPL v3.0

package com.min0777.universaldownloader

import android.content.ClipData
import android.content.ClipboardManager
import android.content.ContentValues
import android.content.Context
import android.content.Intent
import android.net.Uri
import android.os.Build
import android.os.Bundle
import android.os.Environment
import android.provider.MediaStore
import android.view.View
import android.widget.Toast
import androidx.appcompat.app.AlertDialog
import androidx.appcompat.app.AppCompatActivity
import androidx.core.content.FileProvider
import androidx.lifecycle.lifecycleScope
import androidx.recyclerview.widget.LinearLayoutManager
import com.min0777.universaldownloader.databinding.ActivityMainBinding
import com.min0777.universaldownloader.ui.DownloadAdapter
import com.min0777.universaldownloader.ui.HistoryItem
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import org.json.JSONObject
import java.io.File
import java.io.FileInputStream
import java.text.SimpleDateFormat
import java.util.*

class MainActivity : AppCompatActivity() {

    companion object {
        const val EXTRA_AUTO_DOWNLOAD = "omnidl_auto_download"
        /** 前台 Activity 引用：DouyinWebViewResolver 等需要挂载隐藏 WebView 的组件用 */
        @JvmStatic
        var foregroundActivity: MainActivity? = null
    }

    private lateinit var binding: ActivityMainBinding
    private lateinit var adapter: DownloadAdapter
    private val historyItems = mutableListOf<HistoryItem>()
    private var isDownloading = false
    private data class QueuedDownload(val url: String, val audioOnly: Boolean, val maxHeight: Int)
    private val downloadQueue = ArrayDeque<QueuedDownload>()
    private var isAnalyzing = false
    private var lastPromptedClip: String? = null  // P3: analyzeUrl 去重（连点不把 N 个任务串进单线程池各 25s）
    private val logLines = mutableListOf<String>()
    private var lastFilePath: String? = null
    private var lastDownloadUrl: String? = null

    override fun onDestroy() {
        foregroundActivity = null
        super.onDestroy()
    }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        foregroundActivity = this
        binding = ActivityMainBinding.inflate(layoutInflater)
        setContentView(binding.root)
        setupUI()
        loadHistory()
        // 出处静默核验（不影响功能）
        SignatureMark.verify()
        // 动态版本号（ai.x.y.z 自带语义，不加 v 前缀）
        val verName = packageManager.getPackageInfo(packageName, 0).versionName ?: ""
        binding.tvVersion.text = verName
        // 作者徽章：点击直达仓库；2 秒内连点 5 次触发 gRPC 试看实验（隐藏调试入口）
        // 单击的浏览器跳转延迟 2.5s 执行：凑满 5 击则取消，保证连击窗口不被打断
        var authorTapTimes = mutableListOf<Long>()
        val openRepoRunnable = Runnable { AboutBox.open(this, AboutBox.REPO_URL) }
        binding.tvAuthor.setOnClickListener {
            val now = System.currentTimeMillis()
            authorTapTimes = authorTapTimes.filter { now - it < 2000 }.toMutableList()
            authorTapTimes.add(now)
            if (authorTapTimes.size >= 5) {
                authorTapTimes.clear()
                binding.tvAuthor.removeCallbacks(openRepoRunnable)
                addLog("[BiliGrpcTest] Triggering gRPC preview experiment...")
                Thread {
                    val json = com.min0777.universaldownloader.bili.BiliGrpcBridge.testTrial(883362563L, 196018899L)
                    addLog("[BiliGrpcTest] $json")
                }.start()
            } else {
                binding.tvAuthor.removeCallbacks(openRepoRunnable)
                binding.tvAuthor.postDelayed(openRepoRunnable, 2500)
                if (authorTapTimes.size >= 3) {
                    Toast.makeText(this, "Tap ${5 - authorTapTimes.size} more times to trigger debug experiment", Toast.LENGTH_SHORT).show()
                }
            }
        }
        // ⚙ 关于入口（设置式）：仓库地址 / 检查更新 / 作者信息
        binding.btnSettings.setOnClickListener { AboutBox.show(this, isStartup = false) }
        binding.btnProxy.setOnClickListener { showProxyDialog() }
        addLog("=== OmniDL ${binding.tvVersion.text} (qaqmin/OmniDL) started ===")
        handleSharedIntent()
        // 开屏弹窗：展示仓库地址与作者，带「去 GitHub」「检查更新」入口
        binding.root.post {
            if (!isFinishing && !isDestroyed) AboutBox.show(this, isStartup = true)
        }
    }

    // ========== 日志系统 ==========

    private fun addLog(msg: String) {
        val ts = SimpleDateFormat("HH:mm:ss", Locale.getDefault()).format(Date())
        val line = "[$ts] $msg"
        logLines.add(line)
        if (logLines.size > 200) logLines.removeAt(0)
        runOnUiThread {
            binding.tvLog.text = logLines.joinToString("\n")
            binding.scrollLog.post {
                binding.scrollLog.fullScroll(View.FOCUS_DOWN)
            }
        }
    }

    private fun copyLog() {
        val text = logLines.joinToString("\n")
        val clipboard = getSystemService(Context.CLIPBOARD_SERVICE) as ClipboardManager
        clipboard.setPrimaryClip(ClipData.newPlainText("log", text))
        Toast.makeText(this, "Log copied (${logLines.size} lines)", Toast.LENGTH_SHORT).show()
    }

    // ========== URL 提取 ==========

    /**
     * 从分享文本中提取纯净 URL
     * 抖音分享格式: "1.28 xxx 复制打开抖音极速版 https://v.douyin.com/xxx"
     * 小红书格式: "xxx http://xhslink.com/xxx 复制此链接..."
     */
    private fun extractUrl(text: String): String {
        // 方式1: 正则匹配 http/https URL
        val urlRegex = Regex("""https?://[^\s\u4e00-\u9fff]+""")
        val matches = urlRegex.findAll(text).toList()
        if (matches.isNotEmpty()) {
            // 取最长的匹配（通常是最完整的URL）
            var best = matches.maxByOrNull { it.value.length }!!.value
            // 双URL粘连损坏（如 "…/ihttps://…/RNBho6T/"）：截取到第一个路径结尾
            val secondHttp = best.indexOf("http", 8)
            if (secondHttp > 0) best = best.substring(0, secondHttp).trimEnd('/', 'i')
            addLog("URL extracted: $best")
            return best.trimEnd('.', ',', ';', '!', '?', ')', ']', '}', '"', '\'')
        }

        // 方式2: 找 http 开头的子串
        val httpIdx = text.indexOf("http")
        if (httpIdx >= 0) {
            val sub = text.substring(httpIdx)
            val endIdx = sub.indexOf(' ').let { if (it < 0) sub.length else it }
            val raw = sub.substring(0, endIdx).trimEnd('.', ',', ';', '"')
            addLog("URL extracted (fallback): $raw")
            return raw
        }

        addLog("URL extraction failed, raw: $text")
        if (text.contains("抖音")) {
            addLog("Tip: Douyin Lite share text may not include a link; choose Copy Link or paste a v.douyin.com URL directly")
        }
        return text.trim()
    }

    // ========== UI 设置 ==========

    private fun setupUI() {
        adapter = DownloadAdapter(historyItems) { item ->
            // 点击历史项：如果有路径则打开文件，否则重新分析
            if (item.path.isNotEmpty()) {
                openFile(item.path)
            } else {
                binding.etUrl.setText(item.url)
                analyzeUrl(item.url)
            }
        }
        binding.rvHistory.layoutManager = LinearLayoutManager(this)
        binding.rvHistory.adapter = adapter

        binding.btnAnalyze.setOnClickListener {
            val raw = binding.etUrl.text.toString().trim()
            if (raw.isNotEmpty()) {
                val url = extractUrl(raw)
                binding.etUrl.setText(url)
                analyzeUrl(url)
            }
        }

        binding.btnDownload.setOnClickListener {
            // 如果刚下载完，按钮是"Open File"
            if (binding.btnDownload.text == "📂 Open File") {
                lastFilePath?.let { openFile(it) }
                return@setOnClickListener
            }
            val raw = binding.etUrl.text.toString().trim()
            if (raw.isNotEmpty()) {
                val urls = extractAllUrls(raw)
                if (urls.size > 1) {
                    addLog("Batch queued ${urls.size} URLs")
                    Toast.makeText(this, "Queued ${urls.size} links", Toast.LENGTH_SHORT).show()
                    urls.forEach { u -> startDownload(u) }
                } else {
                    val url = urls.firstOrNull() ?: extractUrl(raw)
                    binding.etUrl.setText(url)
                    startDownload(url)
                }
            }
        }

        binding.btnClearHistory.setOnClickListener {
            historyItems.clear()
            adapter.notifyDataSetChanged()
            saveHistory()
            binding.tvEmptyHistory.visibility = View.VISIBLE
        }

        binding.btnPaste.setOnClickListener {
            val clipboard = getSystemService(CLIPBOARD_SERVICE) as ClipboardManager
            val clip = clipboard.primaryClip
            if (clip != null && clip.itemCount > 0) {
                val text = clip.getItemAt(0).text?.toString() ?: ""
                val url = extractUrl(text)
                binding.etUrl.setText(url)
                analyzeUrl(url)
            }
        }

        binding.btnCopyLog.setOnClickListener { copyLog() }
        binding.btnClearLog.setOnClickListener {
            logLines.clear()
            binding.tvLog.text = "Log cleared"
        }

        // 平台登录按钮
        binding.btnLoginBilibili.setOnClickListener { openLogin("bilibili") }
        binding.btnLoginXhs.setOnClickListener { openLogin("xiaohongshu") }
        binding.btnLoginDouyin.setOnClickListener { openLogin("douyin") }
        binding.btnLoginYuanbao.setOnClickListener { openLogin("yuanbao") }
        binding.btnLoginYoutube.setOnClickListener { openLogin("youtube") }
        binding.btnLoginInstagram.setOnClickListener { openLogin("instagram") }
        binding.btnLoginPixiv.setOnClickListener { openLogin("pixiv") }
        binding.btnLoginWeibo.setOnClickListener { openLogin("weibo") }
    }

    private fun openLogin(platform: String) {
        addLog("Opening login page: $platform")
        val intent = Intent(this, LoginActivity::class.java)
        intent.putExtra("platform", platform)
        startActivity(intent)
    }

    override fun onNewIntent(intent: Intent) {
        super.onNewIntent(intent)
        setIntent(intent)
        handleSharedIntent(intent)
    }

    private fun handleSharedIntent(targetIntent: Intent? = intent) {
        if (targetIntent?.action == android.content.Intent.ACTION_SEND) {
            targetIntent.getStringExtra(android.content.Intent.EXTRA_TEXT)?.let { text ->
                addLog("Received share intent: ${text.take(100)}...")
                val url = extractUrl(text)
                binding.etUrl.setText(url)
                if (targetIntent.getBooleanExtra(EXTRA_AUTO_DOWNLOAD, false)) {
                    targetIntent.removeExtra(EXTRA_AUTO_DOWNLOAD)
                    addLog("Quick Share auto-download: $url")
                    startDownload(url)
                } else {
                    analyzeUrl(url)
                }
            }
        }
    }

    // ========== 核心功能 ==========

    private fun analyzeUrl(url: String) {
        // P3: isDownloading 拦截时给用户可见反馈（此前静默 return 连 Toast 都没有）；
        // isAnalyzing 去重——连点不把 N 个任务串进单线程池各 25s

        if (isAnalyzing) {
            Toast.makeText(this, "Analyzing, please wait", Toast.LENGTH_SHORT).show()
            return
        }
        isAnalyzing = true
        binding.progressBar.visibility = View.VISIBLE
        binding.layoutProgress.visibility = View.VISIBLE
        binding.tvProgress.text = "Analyzing..."
        binding.layoutResult.visibility = View.GONE

        addLog("---")
        addLog("Analyzing: $url")

        lifecycleScope.launch {
            try {
                val result = withContext(Dispatchers.IO) {
                    // 先检测平台
                    val detect = PythonBridge.detectPlatform(url)
                    addLog("平台检测: platform=${detect.optString("platform")}, is_image=${detect.optBoolean("is_image")}")
                    // P2⑤: detect 超时/失败（error JSON）时不再空跑第二段 25s 守护——
                    // 串行两段最坏 50s 才出反馈；detect 失败直接透传其 error（含超时文案）
                    if (!detect.optBoolean("success", true) && !detect.has("platform")) {
                        return@withContext detect
                    }
                    // 再分析 URL
                    PythonBridge.analyzeUrl(url)
                }

                hideProgress()
                addLog("分析结果: success=${result.getBoolean("success")}, ${result.optString("error", "")}")

                if (result.getBoolean("success")) {
                    val imgCount = result.optInt("images_count", 0)
                    if (imgCount > 0) {
                        binding.tvResultTitle.text = result.optString("title", "Xiaohongshu Post")
                        binding.tvResultPlatform.text = "Xiaohongshu · ${imgCount} images"
                        binding.btnDownload.text = "Download Images (${imgCount})"
                    } else if (result.getBoolean("success") && result.optInt("formats_count", 0) > 0) {
                        binding.tvResultTitle.text = result.optString("title", "Unknown")
                        binding.tvResultPlatform.text = "上传者: ${result.optString("uploader", "")}"
                        binding.btnDownload.text = "Download Video"
                    } else {
                        binding.tvResultTitle.text = result.optString("title", "Unknown")
                        binding.tvResultPlatform.text = "上传者: ${result.optString("uploader", "")}"
                        binding.btnDownload.text = "Download Video"
                    }
                    binding.layoutResult.visibility = View.VISIBLE
                    binding.btnDownload.isEnabled = true
                    addLog("✓ 识别成功: ${result.optString("title", "")}")
                } else if (result.optBoolean("is_image", false)) {
                    binding.tvResultTitle.text = "Image File"
                    binding.tvResultPlatform.text = "Direct Image"
                    binding.layoutResult.visibility = View.VISIBLE
                    binding.btnDownload.isEnabled = true
                    binding.btnDownload.text = "Download Image"
                    addLog("✓ Detected direct image link")
                } else {
                    val errMsg = result.optString("error", "Unknown error")
                    addLog("✗ Analysis failed: $errMsg")
                    // P2②: 超时不再落 tryExtractImages 双吃第二个 25s——
                    // 挂死场景下兜底同样挂死（P1-1 已同守护）且最坏 50s；
                    // timeout=true 直接出错误文案收束
                    if (result.optBoolean("timeout", false)) {
                        addLog("✗ $errMsg (timed out, skipped web image fallback)")
                        Toast.makeText(this@MainActivity, errMsg, Toast.LENGTH_LONG).show()
                    } else {
                        Toast.makeText(this@MainActivity, "Detection failed, trying web image extraction...", Toast.LENGTH_SHORT).show()
                        tryExtractImages(url)
                    }
                }
            } catch (e: Exception) {
                hideProgress()
                addLog("✗ Analysis error: ${e.message}")
                addLog("Stack: ${e.stackTraceToString().take(300)}")
                Toast.makeText(this@MainActivity, "Error: ${e.message}", Toast.LENGTH_LONG).show()
                tryExtractImages(url)
            }
        }
    }

    private fun tryExtractImages(url: String) {
        addLog("Extracting images from webpage...")
        lifecycleScope.launch {
            try {
                val result = withContext(Dispatchers.IO) {
                    PythonBridge.extractImages(url)
                }
                addLog("图片提取结果: success=${result.getBoolean("success")}, error=${result.optString("error", "")}")
                if (result.getBoolean("success")) {
                    val total = result.getInt("total")
                    if (total > 0) {
                        binding.tvResultTitle.text = "Found $total images"
                        binding.tvResultPlatform.text = "Webpage Image Extractor"
                        binding.layoutResult.visibility = View.VISIBLE
                        binding.btnDownload.isEnabled = true
                        binding.btnDownload.text = "Download Image"
                        addLog("✓ Found $total images")
                    } else {
                        addLog("✗ No images found")
                        Toast.makeText(this@MainActivity, "No images found on page", Toast.LENGTH_SHORT).show()
                    }
                } else {
                    val errMsg = result.optString("error", "Unknown error")
                    addLog("✗ Image extraction failed: $errMsg")
                    Toast.makeText(this@MainActivity, "Unable to detect: $errMsg", Toast.LENGTH_LONG).show()
                }
            } catch (e: Exception) {
                addLog("✗ Image extraction error: ${e.message}")
                Toast.makeText(this@MainActivity, "Parse failed: ${e.message}", Toast.LENGTH_LONG).show()
            }
        }
    }

    /** 抖音口令候选点选：搜索召回 + 逐条探测标题/图数/作者，用户点哪条下哪条 */
    private fun showCandidateDialog(text: String) {
        isDownloading = true
        binding.progressBar.visibility = View.VISIBLE
        binding.layoutProgress.visibility = View.VISIBLE
        binding.tvProgress.text = "Resolving share-text candidates..."
        addLog("---")
        addLog("Douyin share text: searching candidates (~20s)...")
        lifecycleScope.launch {
            try {
                val arr = withContext(Dispatchers.IO) { PythonBridge.douyinCandidates(text) }
                hideProgress()
                isDownloading = false
                binding.btnDownload.isEnabled = true
                if (arr.length() == 0) {
                    addLog("✗ No candidates found (not logged into Douyin / CAPTCHA / no results)")
                    Toast.makeText(this@MainActivity,
                        "Share-text lookup failed: log into Douyin in-app first, or paste a v.douyin.com share link",
                        Toast.LENGTH_LONG).show()
                    return@launch
                }
                val labels = Array(arr.length()) { i ->
                    val o = arr.getJSONObject(i)
                    val t = o.optString("title").replace(10.toChar().toString(), " ").ifBlank { "(Untitled)" }
                    val n = o.optInt("imgs", 0)
                    val author = o.optString("author").ifBlank { "?" }
                    val kindLabel = if (o.optString("kind") == "note") "Photos (" + n + ")" else "Video"
                    kindLabel + " ｜ " + author + " ｜ " + t.take(26)
                }
                addLog("Found " + arr.length() + " candidates, awaiting selection")
                AlertDialog.Builder(this@MainActivity)
                    .setTitle("Select item to download (" + arr.length() + ")")
                    .setItems(labels) { _, which ->
                        val aid = arr.getJSONObject(which).optString("aid")
                        addLog("Selected candidate: " + aid)
                        startDownload("https://www.iesdouyin.com/share/note/" + aid + "/")
                    }
                    .setNegativeButton("Cancel", null)
                    .show()
            } catch (e: Exception) {
                hideProgress()
                isDownloading = false
                binding.btnDownload.isEnabled = true
                addLog("✗ Candidate lookup error: " + e.message)
            }
        }
    }

    private fun updateQueueBadge() {
        val n = downloadQueue.size
        if (n > 0) {
            binding.tvQueueStatus.text = getString(R.string.queue_status, n)
            binding.tvQueueStatus.visibility = View.VISIBLE
        } else {
            binding.tvQueueStatus.visibility = View.GONE
        }
    }

    private fun selectedMaxHeight(): Int = when (binding.spQuality.selectedItemPosition) {
        1 -> 1080
        2 -> 720
        3 -> 480
        else -> 0
    }

    private fun startDownload(url: String, audioOnlyOverride: Boolean? = null, maxHeightOverride: Int? = null) {
        val audioOnly = audioOnlyOverride ?: binding.cbAudioOnly.isChecked
        val maxHeight = maxHeightOverride ?: selectedMaxHeight()
        if (isDownloading) {
            downloadQueue.addLast(QueuedDownload(url, audioOnly, maxHeight))
            updateQueueBadge()
            addLog("Queued (#${downloadQueue.size}): $url" + if (audioOnly) " [Audio Only]" else "")
            Toast.makeText(this, "Added to queue (#${downloadQueue.size})", Toast.LENGTH_SHORT).show()
            return
        }
        // 抖音极速版纯文本口令（无链接/无 ID）：口令只能靠搜索近似定位，
        // 直接下会命中同名作品 —— 先列候选让用户点选，绝不猜。
        if (PythonBridge.isDouyinHandle(url)) {
            showCandidateDialog(url)
            return
        }
        isDownloading = true
        binding.progressBar.visibility = View.VISIBLE
        binding.layoutProgress.visibility = View.VISIBLE
        binding.tvProgress.text = "Preparing download..."
        binding.tvSpeed.text = ""
        binding.btnDownload.isEnabled = false

        addLog("---")
        addLog("Starting download: $url")
        DownloadService.start(this, url)

        lifecycleScope.launch {
            try {
                val detect = withContext(Dispatchers.IO) { PythonBridge.detectPlatform(url) }
                addLog("Download type: is_image=${detect.optBoolean("is_image")}")

                val result = withContext(Dispatchers.IO) {
                    if (!audioOnly && detect.optBoolean("is_image", false))
                        PythonBridge.downloadImage(url) { pct, speed ->
                            runOnUiThread {
                                binding.tvProgress.text = if (speed.startsWith("saved ")) speed.removePrefix("saved ").let { "Saved: $it" } else "$pct%"
                                DownloadService.updateProgress(this@MainActivity, url, pct, speed)
                            }
                        }
                    else
                        PythonBridge.downloadVideo(url, audioOnly = audioOnly, maxHeight = maxHeight) { pct, speed ->
                            runOnUiThread {
                                binding.progressBar.progress = pct
                                binding.tvProgress.text = "$pct%"
                                binding.tvSpeed.text = speed
                                DownloadService.updateProgress(this@MainActivity, url, pct, speed)
                            }
                        }
                }

                hideProgress()
                if (result.optBoolean("success")) {
                    val filename = result.optString("filename", "")
                    val sizeMb = result.optDouble("size_mb", 0.0)

                    // 多图任务: files 数组逐个落盘; 单文件: path 直落
                    val tempFiles = mutableListOf<String>()
                    result.optJSONArray("files")?.let { arr ->
                        for (i in 0 until arr.length()) tempFiles.add(arr.getString(i))
                    }
                    if (tempFiles.isEmpty()) {
                        result.optString("path", "").takeIf { it.isNotEmpty() }?.let { tempFiles.add(it) }
                    }

                    val savedPath = withContext(Dispatchers.IO) {
                        // Pixiv ugoira: needs_ugoira → FFmpegKit concat 合成 MP4（失败保底保留帧图）
                        if (result.optBoolean("needs_ugoira", false) &&
                            result.optString("ugoira_list", "").isNotEmpty() && tempFiles.isNotEmpty()) {
                            val baseName = filename.ifEmpty { "UD_ugoira" }
                            val outPath = File(File(tempFiles[0]).parent, "${baseName}.mp4").absolutePath
                            val merged = MediaMerger.assembleUgoira(result.optString("ugoira_list"), outPath) { pct, msg ->
                                runOnUiThread {
                                    binding.progressBar.progress = pct
                                    binding.tvProgress.text = "$pct%"
                                    binding.tvSpeed.text = msg
                                }
                            }
                            if (merged != null) {
                                addLog("✓ Ugoira merged: ${File(merged).name} (${File(merged).length()/1024/1024}MB)")
                                // 合并产物是 app 私有 cache 文件 → 必须再走 MediaStore 落盘到 Download/
                                saveToMediaStore(merged, baseName)
                            } else {
                                addLog("⚠ Ugoira merge failed, kept ${tempFiles.size} frame images")
                                null
                            }
                        } else if (result.optBoolean("needs_remux", false) && tempFiles.size >= 2) {
                            val baseName = filename.substringBeforeLast(" (").ifEmpty { "UD_bili" }
                            // 输出名必须与输入不同名(ffmpeg不能原地编辑): 加 _merged 后缀
                            val outPath = File(File(tempFiles[0]).parent, "${baseName}_merged.mp4").absolutePath
                            val merged = MediaMerger.remux(tempFiles[0], tempFiles[1], outPath) { pct, msg ->
                                runOnUiThread {
                                    binding.progressBar.progress = pct
                                    binding.tvProgress.text = "$pct%"
                                    binding.tvSpeed.text = msg
                                }
                            }
                            if (merged != null) {
                                addLog("✓ Audio/video merged: ${File(merged).name} (${File(merged).length()/1024/1024}MB)")
                                tempFiles.forEach { f -> runCatching { File(f).delete() } }
                                // 合并产物是 app 私有 cache 文件 → 必须再走 MediaStore 落盘到 Download/
                                saveToMediaStore(merged, baseName)
                            } else {
                                addLog("⚠ Merge failed, kept unmerged video file")
                                null
                            }
                        } else if (result.optBoolean("needs_remux", false) && tempFiles.size == 1 &&
                                   tempFiles[0].endsWith(".ts", ignoreCase = true)) {
                            // HLS 单 ts 产物（91porna/missav）：FFmpegKit 封装 MP4
                            val baseName = filename.substringBeforeLast(" (").ifEmpty { "UD_video" }
                            val outPath = File(File(tempFiles[0]).parent, "${baseName}_merged.mp4").absolutePath
                            val merged = MediaMerger.remuxSingleTs(tempFiles[0], outPath) { pct, msg ->
                                runOnUiThread {
                                    binding.progressBar.progress = pct
                                    binding.tvProgress.text = "$pct%"
                                    binding.tvSpeed.text = msg
                                }
                            }
                            if (merged != null) {
                                addLog("✓ MP4 remuxed: ${File(merged).name} (${File(merged).length()/1024/1024}MB)")
                                runCatching { File(tempFiles[0]).delete() }
                                saveToMediaStore(merged, baseName)
                            } else {
                                addLog("⚠ MP4 remux failed, kept TS file")
                                null
                            }
                        } else null
                    } ?: withContext(Dispatchers.IO) {
                        if (tempFiles.size <= 1) {
                            tempFiles.firstOrNull()?.let { saveToMediaStore(it, filename) } ?: ""
                        } else {
                            // 多图: 每个临时文件按 "<显示名>_N.<真实扩展名>" 落盘
                            val firstPath = tempFiles.firstOrNull()?.let { saveToMediaStore(it, multiName(filename, 1)) } ?: ""
                            tempFiles.drop(1).forEachIndexed { idx, f ->
                                saveToMediaStore(f, multiName(filename, idx + 2))
                            }
                            firstPath
                        }
                    }

                    lastFilePath = savedPath
                    lastDownloadUrl = url
                    addLog("✓ Download complete: $filename (${String.format("%.1f", sizeMb)} MB, ${tempFiles.size} files)")
                    addLog("   Saved to: $savedPath")
                    binding.tvResultTitle.text = "✅ $filename"
                    binding.tvResultPlatform.text = "${String.format("%.1f", sizeMb)} MB | Saved"
                    binding.layoutResult.visibility = View.VISIBLE
                    binding.btnDownload.isEnabled = true
                    binding.btnDownload.text = "📂 Open File"
                    addHistory(url, filename, savedPath, sizeMb)
                } else {
                    addLog("✗ Download failed: ${result.optString("error")}")
                    Toast.makeText(this@MainActivity, "Failed: ${result.optString("error")}", Toast.LENGTH_LONG).show()
                }
            } catch (e: Exception) {
                hideProgress()
                addLog("✗ Download error: ${e.message}")
                Toast.makeText(this@MainActivity, "Error: ${e.message}", Toast.LENGTH_LONG).show()
            } finally {
                isDownloading = false
                val next = if (downloadQueue.isEmpty()) null else downloadQueue.removeFirst()
                updateQueueBadge()
                if (next != null) {
                    addLog("Starting next queued task: ${next.url}")
                    startDownload(next.url, audioOnlyOverride = next.audioOnly, maxHeightOverride = next.maxHeight)
                } else {
                    DownloadService.stop(this@MainActivity)
                    binding.btnDownload.isEnabled = true
                    if (lastFilePath.isNullOrEmpty()) {
                        binding.btnDownload.text = getString(R.string.btn_download)
                    }
                }
            }
        }
    }

    private fun addHistory(url: String, filename: String, filepath: String, sizeMb: Double) {
        val item = HistoryItem(url = url, title = filename, path = filepath,
            size = "${"%.1f".format(sizeMb)} MB", time = System.currentTimeMillis())
        historyItems.add(0, item)
        if (historyItems.size > 100) historyItems.removeAt(historyItems.size - 1)
        adapter.notifyItemInserted(0)
        binding.tvEmptyHistory.visibility = View.GONE
        saveHistory()
    }

    private fun openFile(path: String) {
        try {
            val file = File(path)
            if (!file.exists()) {
                Toast.makeText(this, "File not found: $path", Toast.LENGTH_LONG).show()
                addLog("File not found: $path")
                return
            }
            val uri = FileProvider.getUriForFile(this, "${packageName}.fileprovider", file)
            val lowerPath = path.lowercase(Locale.ROOT)
            val mime = when {
                lowerPath.endsWith(".mp4") || lowerPath.endsWith(".mkv") || lowerPath.endsWith(".webm") -> "video/*"
                lowerPath.endsWith(".m4a") -> "audio/mp4"
                lowerPath.endsWith(".mp3") -> "audio/mpeg"
                lowerPath.endsWith(".opus") -> "audio/opus"
                lowerPath.endsWith(".ogg") -> "audio/ogg"
                lowerPath.endsWith(".flac") -> "audio/flac"
                lowerPath.endsWith(".wav") -> "audio/wav"
                lowerPath.endsWith(".aac") -> "audio/aac"
                lowerPath.endsWith(".jpg") || lowerPath.endsWith(".jpeg") -> "image/jpeg"
                lowerPath.endsWith(".png") -> "image/png"
                lowerPath.endsWith(".gif") -> "image/gif"
                lowerPath.endsWith(".webp") -> "image/webp"
                else -> "*/*"
            }
            val intent = Intent(Intent.ACTION_VIEW).apply {
                setDataAndType(uri, mime)
                addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION)
            }
            startActivity(Intent.createChooser(intent, "Open File"))
        } catch (e: Exception) {
            addLog("Failed to open file: ${e.message}")
            Toast.makeText(this, "Cannot open file: ${e.message}", Toast.LENGTH_SHORT).show()
        }
    }

    private fun hideProgress() {
        isAnalyzing = false  // P3: 解析结束/异常一律复位
        binding.progressBar.visibility = View.GONE
        binding.layoutProgress.visibility = View.GONE
    }

    /**
     * 从显示名 "xxx (3张图)" 剥离统计后缀并拼出第 n 个文件名 "xxx_3.jpg"
     * (扩展名由 saveToMediaStore 按临时文件真实类型决定)
     */
    private fun multiName(displayName: String, n: Int): String {
        val base = displayName.replace(Regex("\\s*\\(\\d+\\s*(?:images?|张图)\\)$"), "")
        return "${base}_$n"
    }

    /**
     * 通过 MediaStore 保存文件到系统 Downloads 目录（相册可见）
     */
    private fun saveToMediaStore(tempPath: String, displayName: String): String {
        val tempFile = File(tempPath)
        if (!tempFile.exists()) return tempPath

        try {
            // 真实扩展名优先取临时文件自身（Python 端按图片类型命名），显示名兜底；
            // displayName 已含扩展名时不再追加，避免落盘 .mp4.mp4 双后缀
            val realExt = tempFile.extension.lowercase()
            val nameWithType = if (realExt.isNotEmpty() && !displayName.endsWith(".$realExt", ignoreCase = true)) {
                "$displayName.$realExt"
            } else {
                displayName
            }
            val lowerName = nameWithType.lowercase(Locale.ROOT)
            val mimeType = when {
                lowerName.endsWith(".mp4") || lowerName.endsWith(".mkv") || lowerName.endsWith(".webm") -> "video/mp4"
                lowerName.endsWith(".m4a") -> "audio/mp4"
                lowerName.endsWith(".mp3") -> "audio/mpeg"
                lowerName.endsWith(".opus") -> "audio/opus"
                lowerName.endsWith(".ogg") -> "audio/ogg"
                lowerName.endsWith(".flac") -> "audio/flac"
                lowerName.endsWith(".wav") -> "audio/wav"
                lowerName.endsWith(".aac") -> "audio/aac"
                lowerName.endsWith(".jpg") || lowerName.endsWith(".jpeg") -> "image/jpeg"
                lowerName.endsWith(".png") -> "image/png"
                lowerName.endsWith(".gif") -> "image/gif"
                lowerName.endsWith(".webp") -> "image/webp"
                else -> "application/octet-stream"
            }

            val values = ContentValues().apply {
                put(MediaStore.Downloads.DISPLAY_NAME, nameWithType)
                put(MediaStore.Downloads.MIME_TYPE, mimeType)
                if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q) {
                    put(MediaStore.Downloads.RELATIVE_PATH, Environment.DIRECTORY_DOWNLOADS)
                    put(MediaStore.Downloads.IS_PENDING, 1)
                }
            }

            val uri = contentResolver.insert(MediaStore.Downloads.EXTERNAL_CONTENT_URI, values)
                ?: return tempPath

            contentResolver.openOutputStream(uri)?.use { out ->
                FileInputStream(tempFile).use { inp -> inp.copyTo(out) }
            }

            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q) {
                values.clear()
                values.put(MediaStore.Downloads.IS_PENDING, 0)
                contentResolver.update(uri, values, null, null)
            }

            // 删除临时文件
            tempFile.delete()

            return "/sdcard/Download/$nameWithType"
        } catch (e: Exception) {
            addLog("MediaStore save failed: ${e.message}, using original path")
            return tempPath
        }
    }

    private fun saveHistory() {
        val json = org.json.JSONArray()
        historyItems.forEach { item ->
            val obj = JSONObject().apply {
                put("url", item.url); put("title", item.title)
                put("size", item.size); put("time", item.time)
                put("path", item.path)
            }
            json.put(obj)
        }
        getSharedPreferences("history", MODE_PRIVATE).edit().putString("items", json.toString()).apply()
    }

    private fun loadHistory() {
        val jsonStr = getSharedPreferences("history", MODE_PRIVATE).getString("items", "[]") ?: "[]"
        try {
            val json = org.json.JSONArray(jsonStr)
            for (i in 0 until json.length()) {
                val obj = json.getJSONObject(i)
                historyItems.add(HistoryItem(
                    obj.getString("url"), obj.getString("title"),
                    obj.getString("size"), obj.getLong("time"),
                    obj.optString("path", "")))
            }
            adapter.notifyDataSetChanged()
            binding.tvEmptyHistory.visibility = if (historyItems.isEmpty()) View.VISIBLE else View.GONE
        } catch (_: Exception) {}
    }

    override fun onWindowFocusChanged(hasFocus: Boolean) {
        super.onWindowFocusChanged(hasFocus)
        if (hasFocus) checkClipboardForLink()
    }

    private fun checkClipboardForLink() {
        try {
            val cm = getSystemService(CLIPBOARD_SERVICE) as ClipboardManager
            val clip = cm.primaryClip ?: return
            if (clip.itemCount == 0) return
            val raw = clip.getItemAt(0).text?.toString()?.trim() ?: return
            if (raw.isEmpty() || raw == lastPromptedClip) return
            if (!raw.contains("http://") && !raw.contains("https://")) return
            val url = extractUrl(raw)
            if (url == binding.etUrl.text?.toString()?.trim()) return
            lastPromptedClip = raw
            com.google.android.material.snackbar.Snackbar
                .make(binding.root, "Link detected in clipboard", com.google.android.material.snackbar.Snackbar.LENGTH_LONG)
                .setAction("Download") {
                    binding.etUrl.setText(url)
                    startDownload(url)
                }
                .show()
        } catch (_: Exception) { }
    }

    /** Safely remove leftover temporary download & merge cache files without touching saved gallery media. */
    fun clearAppCache() {
        lifecycleScope.launch {
            val freedBytes = withContext(Dispatchers.IO) {
                var freed = 0L
                val targets = listOfNotNull(
                    cacheDir,
                    File(filesDir, "downloads"),
                    getExternalFilesDir(null)?.let { File(it, "downloads") }
                )
                for (dir in targets) {
                    if (!dir.exists()) continue
                    dir.walkBottomUp().forEach { f ->
                        if (f != dir && f.isFile && !f.name.endsWith(".json") && !f.name.contains("cookie", ignoreCase = true)) {
                            val len = f.length()
                            if (f.delete()) freed += len
                        }
                    }
                }
                freed
            }
            val mb = String.format("%.1f", freedBytes / (1024.0 * 1024.0))
            addLog("✓ Cleared temporary cache ($mb MB freed)")
            Toast.makeText(this@MainActivity, "Cache cleared ($mb MB freed)", Toast.LENGTH_SHORT).show()
        }
    }

    /** Extract all unique URLs from multi-line batch input (one per line or inline links). */
    private fun extractAllUrls(text: String): List<String> {
        val out = LinkedHashSet<String>()
        for (line in text.lines()) {
            val t = line.trim()
            if (t.isEmpty()) continue
            val matches = Regex("""https?://[^\s\u4e00-\u9fff<>"'\]）)]+""").findAll(t).map { it.value }.toList()
            if (matches.isNotEmpty()) {
                matches.forEach { out.add(it) }
            } else {
                out.add(t)
            }
        }
        return out.toList()
    }

    /** Optional HTTP / SOCKS5 proxy configuration dialog (persisted locally). */
    private fun showProxyDialog() {
        val prefs = getSharedPreferences("omnidl_prefs", MODE_PRIVATE)
        val cur = prefs.getString("custom_proxy", "") ?: ""
        val input = android.widget.EditText(this).apply {
            hint = "http://127.0.0.1:7890 or socks5://127.0.0.1:1080"
            setText(cur)
            setSingleLine(true)
            setPadding(48, 32, 48, 32)
        }
        androidx.appcompat.app.AlertDialog.Builder(this)
            .setTitle("Custom Proxy (HTTP / SOCKS5)")
            .setMessage("Leave empty for direct connection.")
            .setView(input)
            .setPositiveButton("Save") { _, _ ->
                val v = input.text.toString().trim()
                prefs.edit().putString("custom_proxy", v).apply()
                lifecycleScope.launch(Dispatchers.IO) {
                    val applied = PythonBridge.applyProxy(v)
                    withContext(Dispatchers.Main) {
                        val msg = if (applied.isNotEmpty()) "Proxy enabled: $applied" else "Proxy disabled (Direct)"
                        addLog("🌐 $msg")
                        Toast.makeText(this@MainActivity, msg, Toast.LENGTH_SHORT).show()
                    }
                }
            }
            .setNeutralButton("Clear") { _, _ ->
                prefs.edit().remove("custom_proxy").apply()
                lifecycleScope.launch(Dispatchers.IO) {
                    PythonBridge.applyProxy("")
                    withContext(Dispatchers.Main) {
                        addLog("🌐 Proxy cleared (Direct)")
                        Toast.makeText(this@MainActivity, "Proxy cleared (Direct)", Toast.LENGTH_SHORT).show()
                    }
                }
            }
            .setNegativeButton("Cancel", null)
            .show()
    }
}
