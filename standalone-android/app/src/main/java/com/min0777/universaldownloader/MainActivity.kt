// OmniDL - Local Android Media Downloader
// Copyright (C) 2026 qaqmin <https://github.com/qaqmin/OmniDL>
// Licensed under GNU AGPL v3.0

package com.min0777.universaldownloader

import android.content.ClipData
import android.content.ClipboardManager
import android.content.Context
import android.content.Intent
import android.os.Bundle
import android.view.View
import android.widget.AdapterView
import android.widget.Toast
import androidx.appcompat.app.AlertDialog
import androidx.appcompat.app.AppCompatActivity
import androidx.core.content.FileProvider
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.lifecycleScope
import androidx.lifecycle.repeatOnLifecycle
import androidx.recyclerview.widget.LinearLayoutManager
import com.min0777.universaldownloader.databinding.ActivityMainBinding
import com.min0777.universaldownloader.download.AppPreferences
import com.min0777.universaldownloader.download.DownloadEngineState
import com.min0777.universaldownloader.download.DownloadRepository
import com.min0777.universaldownloader.download.MediaStoreSaver
import com.min0777.universaldownloader.download.TaskStatus
import com.min0777.universaldownloader.ui.DownloadAdapter
import com.min0777.universaldownloader.ui.HistoryItem
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import java.io.File
import java.util.Locale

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
    private var isAnalyzing = false
    private var isSyncingPrefs = false
    private var lastPromptedClip: String? = null
    private var lastFilePath: String? = null
    private var lastDownloadUrl: String? = null
    private var lastCompletedTaskId: String? = null

    override fun onDestroy() {
        foregroundActivity = null
        super.onDestroy()
    }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        foregroundActivity = this
        binding = ActivityMainBinding.inflate(layoutInflater)
        setContentView(binding.root)

        DownloadRepository.init(applicationContext)
        MediaStoreSaver.loadHistory(applicationContext)

        setupUI()
        observeDownloadEngine()
        syncPreferencesToUi()

        // Resume any pending queued tasks that survived a process restart
        if (DownloadRepository.state.value.queuedCount > 0) {
            DownloadService.processQueue(this)
        }

        // 出处静默核验（不影响功能）
        SignatureMark.verify()
        val verName = packageManager.getPackageInfo(packageName, 0).versionName ?: ""
        binding.tvVersion.text = verName

        // 作者徽章：点击直达仓库；2 秒内连点 5 次触发 gRPC 试看实验（隐藏调试入口）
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

        // ⚙ 设置入口（独立 SettingsActivity；长按直达关于弹窗）
        binding.btnSettings.setOnClickListener {
            startActivity(Intent(this, SettingsActivity::class.java))
        }
        binding.btnSettings.setOnLongClickListener {
            AboutBox.show(this, isStartup = false)
            true
        }
        binding.btnProxy.setOnClickListener { showProxyDialog() }
        addLog("=== OmniDL ${binding.tvVersion.text} (qaqmin/OmniDL) started ===")
        handleSharedIntent()
        // 开屏弹窗：展示仓库地址与作者，带「去 GitHub」「检查更新」入口
        binding.root.post {
            if (!isFinishing && !isDestroyed) AboutBox.show(this, isStartup = true)
        }
    }

    override fun onResume() {
        super.onResume()
        foregroundActivity = this
        syncPreferencesToUi()
    }

    // ========== 引擎状态订阅 ==========

    private fun observeDownloadEngine() {
        lifecycleScope.launch {
            repeatOnLifecycle(Lifecycle.State.STARTED) {
                launch {
                    DownloadRepository.state.collect { state ->
                        renderEngineState(state)
                    }
                }
                launch {
                    MediaStoreSaver.history.collect { items ->
                        historyItems.clear()
                        historyItems.addAll(items)
                        adapter.notifyDataSetChanged()
                        binding.tvEmptyHistory.visibility = if (historyItems.isEmpty()) View.VISIBLE else View.GONE
                    }
                }
            }
        }
    }

    private fun renderEngineState(state: DownloadEngineState) {
        // 1. Logs
        val logText = if (state.logs.isEmpty()) "" else state.logs.joinToString("\n")
        if (binding.tvLog.text?.toString() != logText) {
            binding.tvLog.text = logText
            binding.scrollLog.post { binding.scrollLog.fullScroll(View.FOCUS_DOWN) }
        }

        // 2. Active task progress
        val active = state.activeTask
        if (active != null) {
            binding.progressBar.visibility = View.VISIBLE
            binding.layoutProgress.visibility = View.VISIBLE
            binding.btnCancelDownload.visibility = View.VISIBLE
            binding.progressBar.progress = active.progress
            binding.tvProgress.text = if (active.progress > 0) "${active.progress}%" else active.statusText.ifEmpty { "Downloading..." }
            binding.tvSpeed.text = active.statusText
        } else if (!isAnalyzing) {
            binding.progressBar.visibility = View.GONE
            binding.layoutProgress.visibility = View.GONE
            binding.btnCancelDownload.visibility = View.GONE
        }

        // 3. Queue & failed badge
        val queued = state.queuedCount
        val failed = state.failedCount
        if (queued > 0 || failed > 0 || active != null) {
            val parts = mutableListOf<String>()
            if (active != null) parts.add("1 running")
            if (queued > 0) parts.add(getString(R.string.queue_status, queued))
            if (failed > 0) parts.add("$failed failed")
            binding.tvQueueStatus.text = parts.joinToString(" · ")
            binding.tvQueueStatus.visibility = View.VISIBLE
        } else {
            binding.tvQueueStatus.visibility = View.GONE
        }

        // 4. Latest completed task result card
        val latestCompleted = state.tasks.lastOrNull { it.status == TaskStatus.COMPLETED }
        if (latestCompleted != null && latestCompleted.id != lastCompletedTaskId) {
            lastCompletedTaskId = latestCompleted.id
            val path = latestCompleted.outputPath.orEmpty()
            if (path.isNotEmpty()) {
                lastFilePath = path
                lastDownloadUrl = latestCompleted.url
                binding.tvResultTitle.text = "✅ ${File(path).name}"
                binding.tvResultPlatform.text = latestCompleted.statusText.ifEmpty { "Saved" }
                binding.layoutResult.visibility = View.VISIBLE
                binding.btnDownload.text = "📂 Open File"
            }
        }
    }

    private fun showQueueDialog() {
        val state = DownloadRepository.state.value
        val items = state.tasks.filter {
            it.status == TaskStatus.RUNNING ||
                it.status == TaskStatus.QUEUED ||
                it.status == TaskStatus.FAILED
        }
        val lines = if (items.isEmpty()) {
            arrayOf("No active, queued, or failed tasks")
        } else {
            items.map { t ->
                val icon = when (t.status) {
                    TaskStatus.RUNNING -> "▶"
                    TaskStatus.QUEUED -> "⏳"
                    TaskStatus.FAILED -> "✗"
                    else -> "•"
                }
                val detail = when (t.status) {
                    TaskStatus.RUNNING -> "${t.progress}% ${t.statusText}"
                    TaskStatus.FAILED -> t.error ?: "Failed"
                    else -> "Queued"
                }
                "$icon ${t.url.take(48)}\n   $detail"
            }.toTypedArray()
        }

        val builder = AlertDialog.Builder(this)
            .setTitle("Download Queue (${state.queuedCount} queued, ${state.failedCount} failed)")
            .setItems(lines) { _, which ->
                val clicked = items.getOrNull(which) ?: return@setItems
                when (clicked.status) {
                    TaskStatus.FAILED -> DownloadService.retryTask(this, clicked.id)
                    TaskStatus.QUEUED, TaskStatus.RUNNING -> DownloadService.cancelTask(this, clicked.id)
                    else -> {}
                }
            }
            .setNegativeButton(android.R.string.ok, null)

        if (state.failedCount > 0) {
            builder.setPositiveButton("Retry Failed") { _, _ ->
                DownloadService.retryAllFailed(this)
            }
        } else if (state.activeTask != null) {
            builder.setPositiveButton("Cancel Active") { _, _ ->
                DownloadService.cancelActive(this)
            }
        }

        if (state.tasks.any { it.status == TaskStatus.COMPLETED || it.status == TaskStatus.FAILED || it.status == TaskStatus.CANCELLED }) {
            builder.setNeutralButton("Clear Finished") { _, _ ->
                DownloadRepository.clearFinished()
            }
        }
        builder.show()
    }

    // ========== 日志系统 ==========

    private fun addLog(msg: String) {
        DownloadRepository.addLog(msg)
    }

    private fun copyLog() {
        val logs = DownloadRepository.state.value.logs
        val text = logs.joinToString("\n")
        val clipboard = getSystemService(Context.CLIPBOARD_SERVICE) as ClipboardManager
        clipboard.setPrimaryClip(ClipData.newPlainText("log", text))
        Toast.makeText(this, "Log copied (${logs.size} lines)", Toast.LENGTH_SHORT).show()
    }

    // ========== 偏好同步 ==========

    private fun syncPreferencesToUi() {
        isSyncingPrefs = true
        try {
            binding.cbAudioOnly.isChecked = AppPreferences.isAudioOnly(this)
            val pos = when (AppPreferences.getMaxHeight(this)) {
                1080 -> 1
                720 -> 2
                480 -> 3
                else -> 0
            }
            if (binding.spQuality.selectedItemPosition != pos) {
                binding.spQuality.setSelection(pos, false)
            }
        } finally {
            isSyncingPrefs = false
        }
    }

    private fun selectedMaxHeight(): Int = when (binding.spQuality.selectedItemPosition) {
        1 -> 1080
        2 -> 720
        3 -> 480
        else -> 0
    }

    // ========== URL 提取 ==========

    private fun extractUrl(text: String): String {
        val urlRegex = Regex("""https?://[^\s\u4e00-\u9fff]+""")
        val matches = urlRegex.findAll(text).toList()
        if (matches.isNotEmpty()) {
            var best = matches.maxByOrNull { it.value.length }!!.value
            val secondHttp = best.indexOf("http", 8)
            if (secondHttp > 0) best = best.substring(0, secondHttp).trimEnd('/', 'i')
            addLog("URL extracted: $best")
            return best.trimEnd('.', ',', ';', '!', '?', ')', ']', '}', '"', '\'')
        }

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
            if (item.path.isNotEmpty()) {
                openFile(item.path)
            } else {
                binding.etUrl.setText(item.url)
                analyzeUrl(item.url)
            }
        }
        binding.rvHistory.layoutManager = LinearLayoutManager(this)
        binding.rvHistory.adapter = adapter

        binding.cbAudioOnly.setOnCheckedChangeListener { _, isChecked ->
            if (!isSyncingPrefs) {
                AppPreferences.setAudioOnly(this, isChecked)
            }
        }

        binding.spQuality.onItemSelectedListener = object : AdapterView.OnItemSelectedListener {
            override fun onItemSelected(parent: AdapterView<*>?, view: View?, position: Int, id: Long) {
                if (!isSyncingPrefs) {
                    AppPreferences.setMaxHeight(this@MainActivity, selectedMaxHeight())
                }
            }
            override fun onNothingSelected(parent: AdapterView<*>?) {}
        }

        binding.tvQueueStatus.setOnClickListener { showQueueDialog() }
        binding.btnCancelDownload.setOnClickListener {
            DownloadService.cancelActive(this)
            Toast.makeText(this, "Cancelling active download...", Toast.LENGTH_SHORT).show()
        }

        binding.btnAnalyze.setOnClickListener {
            val raw = binding.etUrl.text.toString().trim()
            if (raw.isNotEmpty()) {
                val url = extractUrl(raw)
                binding.etUrl.setText(url)
                binding.btnDownload.text = getString(R.string.btn_download)
                analyzeUrl(url)
            }
        }

        binding.btnDownload.setOnClickListener {
            val raw = binding.etUrl.text.toString().trim()
            if (binding.btnDownload.text == "📂 Open File" &&
                (raw.isEmpty() || raw == lastDownloadUrl) &&
                !lastFilePath.isNullOrEmpty()
            ) {
                lastFilePath?.let { openFile(it) }
                return@setOnClickListener
            }
            if (raw.isNotEmpty()) {
                binding.btnDownload.text = getString(R.string.btn_download)
                val urls = extractAllUrls(raw)
                if (urls.size > 1) {
                    val audioOnly = binding.cbAudioOnly.isChecked
                    val maxHeight = selectedMaxHeight()
                    DownloadService.enqueueBatch(this, urls, audioOnly, maxHeight)
                    Toast.makeText(this, "Queued ${urls.size} links", Toast.LENGTH_SHORT).show()
                } else {
                    val url = urls.firstOrNull() ?: extractUrl(raw)
                    binding.etUrl.setText(url)
                    startDownload(url)
                }
            }
        }

        binding.btnClearHistory.setOnClickListener {
            MediaStoreSaver.clearHistory(this)
        }

        binding.btnPaste.setOnClickListener {
            val clipboard = getSystemService(CLIPBOARD_SERVICE) as ClipboardManager
            val clip = clipboard.primaryClip
            if (clip != null && clip.itemCount > 0) {
                val text = clip.getItemAt(0).text?.toString() ?: ""
                val url = extractUrl(text)
                binding.etUrl.setText(url)
                binding.btnDownload.text = getString(R.string.btn_download)
                analyzeUrl(url)
            }
        }

        binding.btnCopyLog.setOnClickListener { copyLog() }
        binding.btnClearLog.setOnClickListener {
            DownloadRepository.clearLogs()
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
        if (targetIntent?.action == Intent.ACTION_SEND) {
            targetIntent.getStringExtra(Intent.EXTRA_TEXT)?.let { text ->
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
                    val detect = PythonBridge.detectPlatform(url)
                    addLog("平台检测: platform=${detect.optString("platform")}, is_image=${detect.optBoolean("is_image")}")
                    if (!detect.optBoolean("success", true) && !detect.has("platform")) {
                        return@withContext detect
                    }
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
        isAnalyzing = true
        binding.progressBar.visibility = View.VISIBLE
        binding.layoutProgress.visibility = View.VISIBLE
        binding.tvProgress.text = "Resolving share-text candidates..."
        addLog("---")
        addLog("Douyin share text: searching candidates (~20s)...")
        lifecycleScope.launch {
            try {
                val arr = withContext(Dispatchers.IO) { PythonBridge.douyinCandidates(text) }
                hideProgress()
                if (arr.length() == 0) {
                    addLog("✗ No candidates found (not logged into Douyin / CAPTCHA / no results)")
                    Toast.makeText(
                        this@MainActivity,
                        "Share-text lookup failed: log into Douyin in-app first, or paste a v.douyin.com share link",
                        Toast.LENGTH_LONG
                    ).show()
                    return@launch
                }
                val labels = Array(arr.length()) { i ->
                    val o = arr.getJSONObject(i)
                    val t = o.optString("title").replace(10.toChar().toString(), " ").ifBlank { "(Untitled)" }
                    val n = o.optInt("imgs", 0)
                    val author = o.optString("author").ifBlank { "?" }
                    val kindLabel = if (o.optString("kind") == "note") "Photos ($n)" else "Video"
                    "$kindLabel ｜ $author ｜ ${t.take(26)}"
                }
                addLog("Found ${arr.length()} candidates, awaiting selection")
                AlertDialog.Builder(this@MainActivity)
                    .setTitle("Select item to download (${arr.length()})")
                    .setItems(labels) { _, which ->
                        val aid = arr.getJSONObject(which).optString("aid")
                        addLog("Selected candidate: $aid")
                        startDownload("https://www.iesdouyin.com/share/note/$aid/")
                    }
                    .setNegativeButton("Cancel", null)
                    .show()
            } catch (e: Exception) {
                hideProgress()
                addLog("✗ Candidate lookup error: ${e.message}")
            }
        }
    }

    private fun startDownload(url: String, audioOnlyOverride: Boolean? = null, maxHeightOverride: Int? = null) {
        val audioOnly = audioOnlyOverride ?: binding.cbAudioOnly.isChecked
        val maxHeight = maxHeightOverride ?: selectedMaxHeight()
        if (PythonBridge.isDouyinHandle(url)) {
            showCandidateDialog(url)
            return
        }
        val hadActive = DownloadRepository.state.value.activeTask != null
        DownloadService.enqueue(this, url, audioOnly, maxHeight)
        if (hadActive) {
            val qCount = DownloadRepository.state.value.queuedCount + 1
            Toast.makeText(this, "Added to queue (#$qCount)", Toast.LENGTH_SHORT).show()
        }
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
        isAnalyzing = false
        if (DownloadRepository.state.value.activeTask == null) {
            binding.progressBar.visibility = View.GONE
            binding.layoutProgress.visibility = View.GONE
        }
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
        } catch (_: Exception) {
        }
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
            val mb = String.format(Locale.US, "%.1f", freedBytes / (1024.0 * 1024.0))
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
        val cur = AppPreferences.getProxyUrl(this)
        val input = android.widget.EditText(this).apply {
            hint = "http://127.0.0.1:7890 or socks5://127.0.0.1:1080"
            setText(cur)
            setSingleLine(true)
            setPadding(48, 32, 48, 32)
        }
        AlertDialog.Builder(this)
            .setTitle("Custom Proxy (HTTP / SOCKS5)")
            .setMessage("Leave empty for direct connection.")
            .setView(input)
            .setPositiveButton("Save") { _, _ ->
                val v = input.text.toString().trim()
                AppPreferences.setProxyUrl(this, v)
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
                AppPreferences.setProxyUrl(this, "")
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
