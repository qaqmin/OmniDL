// OmniDL - Local Android Media Downloader
// Copyright (C) 2026 qaqmin <https://github.com/qaqmin/OmniDL>
// Licensed under GNU AGPL v3.0

package com.min0777.universaldownloader

import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.app.Service
import android.content.Context
import android.content.Intent
import android.content.pm.ServiceInfo
import android.net.ConnectivityManager
import android.net.NetworkCapabilities
import android.os.Build
import android.os.IBinder
import androidx.core.app.NotificationCompat
import androidx.core.content.ContextCompat
import com.min0777.universaldownloader.download.AppPreferences
import com.min0777.universaldownloader.download.DownloadRepository
import com.min0777.universaldownloader.download.DownloadTask
import com.min0777.universaldownloader.download.MediaStoreSaver
import com.min0777.universaldownloader.download.TaskStatus
import com.min0777.universaldownloader.ui.HistoryItem
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.cancel
import kotlinx.coroutines.isActive
import kotlinx.coroutines.launch
import java.io.File
import java.util.Locale

/**
 * Foreground download engine service that owns queue execution independently of
 * MainActivity's lifecycle, keeps downloads alive in the background, and exposes
 * live progress + a one-tap Cancel action in the system notification tray.
 */
class DownloadService : Service() {

    private val serviceScope = CoroutineScope(SupervisorJob() + Dispatchers.IO)
    private val consumerLock = Any()

    @Volatile
    private var consumerJob: Job? = null

    @Volatile
    private var activeTaskJob: Job? = null

    @Volatile
    private var activeTaskId: String? = null

    @Volatile
    private var lastNotifUpdateMs: Long = 0L

    override fun onCreate() {
        super.onCreate()
        DownloadRepository.init(applicationContext)
        MediaStoreSaver.loadHistory(applicationContext)
    }

    override fun onBind(intent: Intent?): IBinder? = null

    override fun onDestroy() {
        activeTaskJob?.cancel()
        consumerJob?.cancel()
        serviceScope.cancel()
        super.onDestroy()
    }

    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
        DownloadRepository.init(applicationContext)
        when (intent?.action) {
            ACTION_ENQUEUE -> {
                val url = intent.getStringExtra(EXTRA_URL)?.trim().orEmpty()
                if (url.isNotEmpty()) {
                    val audioOnly = intent.getBooleanExtra(EXTRA_AUDIO_ONLY, AppPreferences.isAudioOnly(this))
                    val maxHeight = intent.getIntExtra(EXTRA_MAX_HEIGHT, AppPreferences.getMaxHeight(this))
                    DownloadRepository.enqueue(url, audioOnly, maxHeight)
                    DownloadRepository.addLog(
                        "Queued: $url" + if (audioOnly) " [Audio Only]" else ""
                    )
                    ensureForeground(url, -1, getString(R.string.notif_downloading))
                    kickConsumer()
                }
            }
            ACTION_ENQUEUE_BATCH -> {
                val urls = intent.getStringArrayListExtra(EXTRA_URLS).orEmpty()
                if (urls.isNotEmpty()) {
                    val audioOnly = intent.getBooleanExtra(EXTRA_AUDIO_ONLY, AppPreferences.isAudioOnly(this))
                    val maxHeight = intent.getIntExtra(EXTRA_MAX_HEIGHT, AppPreferences.getMaxHeight(this))
                    val added = DownloadRepository.enqueueBatch(urls, audioOnly, maxHeight)
                    if (added.isNotEmpty()) {
                        DownloadRepository.addLog("Batch queued ${added.size} link(s)")
                        ensureForeground(added.first().url, -1, getString(R.string.notif_downloading))
                        kickConsumer()
                    }
                }
            }
            ACTION_CANCEL_ACTIVE -> {
                val id = activeTaskId
                if (id != null) {
                    DownloadRepository.cancelTask(id)
                    DownloadRepository.addLog("Cancelled active download")
                } else {
                    DownloadRepository.cancelActive()
                }
                activeTaskJob?.cancel()
            }
            ACTION_CANCEL_TASK -> {
                val id = intent.getStringExtra(EXTRA_TASK_ID)
                if (!id.isNullOrEmpty()) {
                    DownloadRepository.cancelTask(id)
                    if (id == activeTaskId) {
                        activeTaskJob?.cancel()
                    }
                    DownloadRepository.addLog("Cancelled task")
                }
            }
            ACTION_RETRY_TASK -> {
                val id = intent.getStringExtra(EXTRA_TASK_ID)
                if (!id.isNullOrEmpty()) {
                    val retried = DownloadRepository.retryTask(id)
                    if (retried != null) {
                        DownloadRepository.addLog("Retrying: ${retried.url}")
                        ensureForeground(retried.url, -1, getString(R.string.notif_downloading))
                        kickConsumer()
                    }
                }
            }
            ACTION_RETRY_FAILED -> {
                val retried = DownloadRepository.retryAllFailed()
                if (retried.isNotEmpty()) {
                    DownloadRepository.addLog("Retrying ${retried.size} failed task(s)")
                    ensureForeground(retried.first().url, -1, getString(R.string.notif_downloading))
                    kickConsumer()
                }
            }
            ACTION_PROCESS_QUEUE -> {
                val next = DownloadRepository.nextQueued()
                if (next != null) {
                    ensureForeground(next.url, -1, getString(R.string.notif_downloading))
                    kickConsumer()
                } else if (consumerJob?.isActive != true) {
                    stopServiceGracefully()
                }
            }
            // Legacy notification-only actions kept for backward compatibility
            ACTION_STOP -> {
                stopServiceGracefully()
                return START_NOT_STICKY
            }
            ACTION_START, ACTION_PROGRESS -> {
                val title = intent.getStringExtra(EXTRA_TITLE) ?: getString(R.string.notif_downloading)
                val pct = intent.getIntExtra(EXTRA_PCT, -1)
                val status = intent.getStringExtra(EXTRA_STATUS) ?: ""
                if (intent.action == ACTION_START) {
                    ensureForeground(title, pct, status)
                } else {
                    notifyProgress(title, pct, status, force = false)
                }
            }
        }
        return START_NOT_STICKY
    }

    private fun kickConsumer() {
        synchronized(consumerLock) {
            if (consumerJob?.isActive == true) return
            consumerJob = serviceScope.launch {
                try {
                    while (isActive) {
                        val next = DownloadRepository.nextQueued()
                        if (next == null) {
                            val shouldExit = synchronized(consumerLock) {
                                if (DownloadRepository.nextQueued() == null) {
                                    consumerJob = null
                                    true
                                } else {
                                    false
                                }
                            }
                            if (shouldExit) break
                            continue
                        }
                        activeTaskId = next.id
                        val job = launch {
                            executeTask(next)
                        }
                        activeTaskJob = job
                        job.join()
                        activeTaskJob = null
                        activeTaskId = null
                    }
                } finally {
                    activeTaskJob = null
                    activeTaskId = null
                    val stillIdle = synchronized(consumerLock) {
                        if (consumerJob == coroutineContext[Job]) {
                            consumerJob = null
                        }
                        consumerJob == null && DownloadRepository.nextQueued() == null
                    }
                    if (stillIdle) {
                        stopServiceGracefully()
                    }
                }
            }
        }
    }

    private fun executeTask(task: DownloadTask) {
        DownloadRepository.markRunning(task.id, "Preparing download...")
        DownloadRepository.addLog("---")
        DownloadRepository.addLog("Starting download: ${task.url}")
        notifyProgress(task.url, -1, "Preparing download...", force = true)

        if (AppPreferences.isWifiOnly(applicationContext) && !isOnUnmeteredNetwork()) {
            val msg = "Wi-Fi only mode enabled; connect to Wi-Fi and tap Retry"
            DownloadRepository.markFailed(task.id, msg)
            DownloadRepository.addLog("✗ $msg")
            return
        }

        try {
            // Sync persisted proxy before hitting network
            runCatching {
                PythonBridge.applyProxy(AppPreferences.getProxyUrl(applicationContext))
            }

            val detect = PythonBridge.detectPlatform(task.url)
            if (isTaskCancelled(task.id)) throw CancellationException("Cancelled")
            val isImage = detect.optBoolean("is_image", false)
            DownloadRepository.addLog("Download type: is_image=$isImage")

            val result = if (!task.audioOnly && isImage) {
                PythonBridge.downloadImage(task.url) { pct, speed ->
                    if (isTaskCancelled(task.id)) return@downloadImage
                    val label = if (speed.startsWith("saved ")) {
                        "Saved: ${speed.removePrefix("saved ")}"
                    } else {
                        "$pct%"
                    }
                    DownloadRepository.updateProgress(task.id, pct, label)
                    notifyProgress(task.url, pct, speed, force = false)
                }
            } else {
                PythonBridge.downloadVideo(
                    task.url,
                    audioOnly = task.audioOnly,
                    maxHeight = task.maxHeight
                ) { pct, speed ->
                    if (isTaskCancelled(task.id)) return@downloadVideo
                    DownloadRepository.updateProgress(task.id, pct, speed.ifEmpty { "$pct%" })
                    notifyProgress(task.url, pct, speed, force = false)
                }
            }

            if (isTaskCancelled(task.id)) throw CancellationException("Cancelled")

            if (result.optBoolean("success")) {
                val filename = result.optString("filename", "")
                val sizeMb = result.optDouble("size_mb", 0.0)
                val subdir = AppPreferences.getCustomSubdir(applicationContext)

                val tempFiles = mutableListOf<String>()
                result.optJSONArray("files")?.let { arr ->
                    for (i in 0 until arr.length()) tempFiles.add(arr.getString(i))
                }
                if (tempFiles.isEmpty()) {
                    result.optString("path", "").takeIf { it.isNotEmpty() }?.let { tempFiles.add(it) }
                }

                val mergedSavedPath = when {
                    result.optBoolean("needs_ugoira", false) &&
                        result.optString("ugoira_list", "").isNotEmpty() &&
                        tempFiles.isNotEmpty() -> {
                        val baseName = filename.ifEmpty { "UD_ugoira" }
                        val outPath = File(File(tempFiles[0]).parent, "${baseName}.mp4").absolutePath
                        val merged = MediaMerger.assembleUgoira(result.optString("ugoira_list"), outPath) { pct, msg ->
                            DownloadRepository.updateProgress(task.id, pct, msg)
                            notifyProgress(task.url, pct, msg, force = false)
                        }
                        if (merged != null) {
                            DownloadRepository.addLog("✓ Ugoira merged: ${File(merged).name} (${File(merged).length() / 1024 / 1024}MB)")
                            tempFiles.forEach { f -> if (f != merged) runCatching { File(f).delete() } }
                            MediaStoreSaver.saveToDownloads(applicationContext, merged, baseName, subdir)
                        } else {
                            DownloadRepository.addLog("⚠ Ugoira merge failed, kept ${tempFiles.size} frame images")
                            null
                        }
                    }
                    result.optBoolean("needs_remux", false) && tempFiles.size >= 2 -> {
                        val baseName = filename.substringBeforeLast(" (").ifEmpty { "UD_bili" }
                        val outPath = File(File(tempFiles[0]).parent, "${baseName}_merged.mp4").absolutePath
                        val merged = MediaMerger.remux(tempFiles[0], tempFiles[1], outPath) { pct, msg ->
                            DownloadRepository.updateProgress(task.id, pct, msg)
                            notifyProgress(task.url, pct, msg, force = false)
                        }
                        if (merged != null) {
                            DownloadRepository.addLog("✓ Audio/video merged: ${File(merged).name} (${File(merged).length() / 1024 / 1024}MB)")
                            tempFiles.forEach { f -> runCatching { File(f).delete() } }
                            MediaStoreSaver.saveToDownloads(applicationContext, merged, baseName, subdir)
                        } else {
                            DownloadRepository.addLog("⚠ Merge failed, kept unmerged video file")
                            null
                        }
                    }
                    result.optBoolean("needs_remux", false) &&
                        tempFiles.size == 1 &&
                        tempFiles[0].endsWith(".ts", ignoreCase = true) -> {
                        val baseName = filename.substringBeforeLast(" (").ifEmpty { "UD_video" }
                        val outPath = File(File(tempFiles[0]).parent, "${baseName}_merged.mp4").absolutePath
                        val merged = MediaMerger.remuxSingleTs(tempFiles[0], outPath) { pct, msg ->
                            DownloadRepository.updateProgress(task.id, pct, msg)
                            notifyProgress(task.url, pct, msg, force = false)
                        }
                        if (merged != null) {
                            DownloadRepository.addLog("✓ MP4 remuxed: ${File(merged).name} (${File(merged).length() / 1024 / 1024}MB)")
                            runCatching { File(tempFiles[0]).delete() }
                            MediaStoreSaver.saveToDownloads(applicationContext, merged, baseName, subdir)
                        } else {
                            DownloadRepository.addLog("⚠ MP4 remux failed, kept TS file")
                            null
                        }
                    }
                    else -> null
                }

                val savedPath = mergedSavedPath ?: if (tempFiles.size <= 1) {
                    tempFiles.firstOrNull()?.let {
                        MediaStoreSaver.saveToDownloads(applicationContext, it, filename, subdir)
                    } ?: ""
                } else {
                    val firstPath = tempFiles.firstOrNull()?.let {
                        MediaStoreSaver.saveToDownloads(applicationContext, it, MediaStoreSaver.multiName(filename, 1), subdir)
                    } ?: ""
                    tempFiles.drop(1).forEachIndexed { idx, f ->
                        MediaStoreSaver.saveToDownloads(applicationContext, f, MediaStoreSaver.multiName(filename, idx + 2), subdir)
                    }
                    firstPath
                }

                val sizeText = String.format(Locale.US, "%.1f MB", sizeMb)
                DownloadRepository.markCompleted(task.id, savedPath, "$sizeText | Saved")
                DownloadRepository.addLog("✓ Download complete: $filename ($sizeText, ${tempFiles.size} files)")
                DownloadRepository.addLog("   Saved to: $savedPath")
                MediaStoreSaver.addHistory(
                    applicationContext,
                    HistoryItem(
                        url = task.url,
                        title = filename.ifEmpty { File(savedPath).name },
                        size = sizeText,
                        time = System.currentTimeMillis(),
                        path = savedPath
                    )
                )
            } else {
                val err = result.optString("error").ifBlank { "Download failed" }
                DownloadRepository.markFailed(task.id, err)
                DownloadRepository.addLog("✗ Download failed: $err")
            }
        } catch (ce: CancellationException) {
            DownloadRepository.cancelTask(task.id)
            DownloadRepository.addLog("⏹ Task cancelled: ${task.url}")
            throw ce
        } catch (e: Exception) {
            if (isTaskCancelled(task.id)) {
                DownloadRepository.addLog("⏹ Task cancelled: ${task.url}")
            } else {
                val err = e.message ?: "Unknown error"
                DownloadRepository.markFailed(task.id, err)
                DownloadRepository.addLog("✗ Download error: $err")
            }
        }
    }

    private fun isTaskCancelled(taskId: String): Boolean {
        val current = DownloadRepository.state.value.tasks.firstOrNull { it.id == taskId }
        return current?.status == TaskStatus.CANCELLED
    }

    private fun isOnUnmeteredNetwork(): Boolean {
        return try {
            val cm = getSystemService(Context.CONNECTIVITY_SERVICE) as? ConnectivityManager ?: return true
            val active = cm.activeNetwork ?: return false
            val caps = cm.getNetworkCapabilities(active) ?: return false
            caps.hasCapability(NetworkCapabilities.NET_CAPABILITY_NOT_METERED) ||
                caps.hasTransport(NetworkCapabilities.TRANSPORT_WIFI) ||
                caps.hasTransport(NetworkCapabilities.TRANSPORT_ETHERNET)
        } catch (_: Exception) {
            true
        }
    }

    private fun stopServiceGracefully() {
        try {
            stopForeground(STOP_FOREGROUND_REMOVE)
        } catch (_: Exception) {
        }
        stopSelf()
    }

    private fun ensureForeground(title: String, pct: Int, status: String) {
        ensureChannel()
        val notif = buildNotification(title, pct, status)
        try {
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q) {
                startForeground(NOTIF_ID, notif, ServiceInfo.FOREGROUND_SERVICE_TYPE_DATA_SYNC)
            } else {
                startForeground(NOTIF_ID, notif)
            }
        } catch (_: Exception) {
            // Gracefully ignore if notification/FGS permission is denied on API 33+
        }
    }

    private fun notifyProgress(title: String, pct: Int, status: String, force: Boolean) {
        val now = System.currentTimeMillis()
        if (!force && now - lastNotifUpdateMs < 500L && pct in 1..99) return
        lastNotifUpdateMs = now
        ensureChannel()
        val notif = buildNotification(title, pct, status)
        try {
            val nm = getSystemService(Context.NOTIFICATION_SERVICE) as NotificationManager
            nm.notify(NOTIF_ID, notif)
        } catch (_: Exception) {
        }
    }

    private fun ensureChannel() {
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
            val nm = getSystemService(Context.NOTIFICATION_SERVICE) as NotificationManager
            if (nm.getNotificationChannel(CHANNEL_ID) == null) {
                val ch = NotificationChannel(
                    CHANNEL_ID,
                    getString(R.string.notif_channel_name),
                    NotificationManager.IMPORTANCE_LOW
                )
                ch.setShowBadge(false)
                nm.createNotificationChannel(ch)
            }
        }
    }

    private fun buildNotification(title: String, pct: Int, status: String): Notification {
        val openIntent = Intent(this, MainActivity::class.java).apply {
            flags = Intent.FLAG_ACTIVITY_SINGLE_TOP or Intent.FLAG_ACTIVITY_CLEAR_TOP
        }
        val pi = PendingIntent.getActivity(
            this, 0, openIntent,
            PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE
        )
        val cancelIntent = Intent(this, DownloadService::class.java).apply {
            action = ACTION_CANCEL_ACTIVE
        }
        val cancelPi = PendingIntent.getService(
            this, 1, cancelIntent,
            PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE
        )
        val queued = DownloadRepository.state.value.queuedCount
        val queueSuffix = if (queued > 0) " (+$queued)" else ""
        val contentText = when {
            status.isNotEmpty() && pct in 0..100 -> "$pct% · $status$queueSuffix"
            pct in 0..100 -> "$pct%$queueSuffix"
            status.isNotEmpty() -> "$status$queueSuffix"
            else -> "${getString(R.string.notif_downloading)}$queueSuffix"
        }
        val builder = NotificationCompat.Builder(this, CHANNEL_ID)
            .setSmallIcon(R.mipmap.ic_launcher)
            .setContentTitle(title.take(60))
            .setContentText(contentText)
            .setContentIntent(pi)
            .setOngoing(true)
            .setOnlyAlertOnce(true)
            .setPriority(NotificationCompat.PRIORITY_LOW)
            .addAction(android.R.drawable.ic_menu_close_clear_cancel, getString(android.R.string.cancel), cancelPi)
        if (pct in 0..100) {
            builder.setProgress(100, pct, false)
        } else {
            builder.setProgress(0, 0, true)
        }
        return builder.build()
    }

    companion object {
        private const val CHANNEL_ID = "omnidl_downloads"
        private const val NOTIF_ID = 1045

        private const val ACTION_START = "com.min0777.universaldownloader.DOWNLOAD_START"
        private const val ACTION_PROGRESS = "com.min0777.universaldownloader.DOWNLOAD_PROGRESS"
        private const val ACTION_STOP = "com.min0777.universaldownloader.DOWNLOAD_STOP"

        private const val ACTION_ENQUEUE = "com.min0777.universaldownloader.ACTION_ENQUEUE"
        private const val ACTION_ENQUEUE_BATCH = "com.min0777.universaldownloader.ACTION_ENQUEUE_BATCH"
        private const val ACTION_CANCEL_ACTIVE = "com.min0777.universaldownloader.ACTION_CANCEL_ACTIVE"
        private const val ACTION_CANCEL_TASK = "com.min0777.universaldownloader.ACTION_CANCEL_TASK"
        private const val ACTION_RETRY_TASK = "com.min0777.universaldownloader.ACTION_RETRY_TASK"
        private const val ACTION_RETRY_FAILED = "com.min0777.universaldownloader.ACTION_RETRY_FAILED"
        private const val ACTION_PROCESS_QUEUE = "com.min0777.universaldownloader.ACTION_PROCESS_QUEUE"

        private const val EXTRA_TITLE = "title"
        private const val EXTRA_PCT = "pct"
        private const val EXTRA_STATUS = "status"
        private const val EXTRA_URL = "url"
        private const val EXTRA_URLS = "urls"
        private const val EXTRA_AUDIO_ONLY = "audio_only"
        private const val EXTRA_MAX_HEIGHT = "max_height"
        private const val EXTRA_TASK_ID = "task_id"

        @Volatile
        private var lastUpdateMs = 0L

        fun enqueue(context: Context, url: String, audioOnly: Boolean, maxHeight: Int) {
            try {
                val i = Intent(context, DownloadService::class.java).apply {
                    action = ACTION_ENQUEUE
                    putExtra(EXTRA_URL, url)
                    putExtra(EXTRA_AUDIO_ONLY, audioOnly)
                    putExtra(EXTRA_MAX_HEIGHT, maxHeight)
                }
                ContextCompat.startForegroundService(context, i)
            } catch (_: Exception) {
            }
        }

        fun enqueueBatch(context: Context, urls: List<String>, audioOnly: Boolean, maxHeight: Int) {
            if (urls.isEmpty()) return
            try {
                val i = Intent(context, DownloadService::class.java).apply {
                    action = ACTION_ENQUEUE_BATCH
                    putStringArrayListExtra(EXTRA_URLS, ArrayList(urls))
                    putExtra(EXTRA_AUDIO_ONLY, audioOnly)
                    putExtra(EXTRA_MAX_HEIGHT, maxHeight)
                }
                ContextCompat.startForegroundService(context, i)
            } catch (_: Exception) {
            }
        }

        fun cancelActive(context: Context) {
            try {
                val i = Intent(context, DownloadService::class.java).apply {
                    action = ACTION_CANCEL_ACTIVE
                }
                context.startService(i)
            } catch (_: Exception) {
            }
        }

        fun cancelTask(context: Context, taskId: String) {
            try {
                val i = Intent(context, DownloadService::class.java).apply {
                    action = ACTION_CANCEL_TASK
                    putExtra(EXTRA_TASK_ID, taskId)
                }
                context.startService(i)
            } catch (_: Exception) {
            }
        }

        fun retryTask(context: Context, taskId: String) {
            try {
                val i = Intent(context, DownloadService::class.java).apply {
                    action = ACTION_RETRY_TASK
                    putExtra(EXTRA_TASK_ID, taskId)
                }
                ContextCompat.startForegroundService(context, i)
            } catch (_: Exception) {
            }
        }

        fun retryAllFailed(context: Context) {
            try {
                val i = Intent(context, DownloadService::class.java).apply {
                    action = ACTION_RETRY_FAILED
                }
                ContextCompat.startForegroundService(context, i)
            } catch (_: Exception) {
            }
        }

        fun processQueue(context: Context) {
            try {
                val i = Intent(context, DownloadService::class.java).apply {
                    action = ACTION_PROCESS_QUEUE
                }
                ContextCompat.startForegroundService(context, i)
            } catch (_: Exception) {
            }
        }

        fun start(context: Context, title: String) {
            try {
                val i = Intent(context, DownloadService::class.java).apply {
                    action = ACTION_START
                    putExtra(EXTRA_TITLE, title)
                }
                ContextCompat.startForegroundService(context, i)
            } catch (_: Exception) {
            }
        }

        fun updateProgress(context: Context, title: String, pct: Int, status: String) {
            val now = System.currentTimeMillis()
            if (now - lastUpdateMs < 500L && pct in 1..99) return
            lastUpdateMs = now
            try {
                val i = Intent(context, DownloadService::class.java).apply {
                    action = ACTION_PROGRESS
                    putExtra(EXTRA_TITLE, title)
                    putExtra(EXTRA_PCT, pct)
                    putExtra(EXTRA_STATUS, status)
                }
                context.startService(i)
            } catch (_: Exception) {
            }
        }

        fun stop(context: Context) {
            try {
                val i = Intent(context, DownloadService::class.java).apply {
                    action = ACTION_STOP
                }
                context.startService(i)
            } catch (_: Exception) {
            }
        }
    }
}
