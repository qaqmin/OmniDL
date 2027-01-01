// OmniDL - Local Android Media Downloader
// Copyright (C) 2026 qaqmin <https://github.com/qaqmin/OmniDL>
// Licensed under GNU AGPL v3.0

package com.min0777.universaldownloader.download

import android.content.ContentValues
import android.content.Context
import android.os.Build
import android.os.Environment
import android.provider.MediaStore
import com.min0777.universaldownloader.ui.HistoryItem
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import org.json.JSONArray
import org.json.JSONObject
import java.io.File
import java.io.FileInputStream
import java.util.Locale

/**
 * Application-context safe MediaStore writer and download history store.
 * Keeps full compatibility with the existing SharedPreferences("history") schema
 * while raising the retained history limit to 500 items and supporting an optional
 * sanitized Downloads subdirectory.
 */
object MediaStoreSaver {
    private const val HISTORY_PREFS = "history"
    private const val KEY_ITEMS = "items"
    private const val MAX_HISTORY = 500

    private val historyLock = Any()
    private val _history = MutableStateFlow<List<HistoryItem>>(emptyList())
    val history: StateFlow<List<HistoryItem>> = _history.asStateFlow()

    fun multiName(displayName: String, n: Int): String {
        val base = displayName.replace(Regex("\\s*\\(\\d+\\s*(?:images?|张图)\\)$"), "")
        return "${base}_$n"
    }

    fun sanitizeFileName(raw: String): String {
        val cleaned = raw.trim()
            .replace("..", "")
            .replace("/", "_")
            .replace("\\", "_")
            .replace(Regex("""[:*?"<>|\u0000-\u001F]"""), "_")
            .trim('.', '_')
            .trim()
        return cleaned.ifEmpty { "OmniDL_media" }
    }

    fun mimeTypeForName(name: String): String {
        val lower = name.lowercase(Locale.ROOT)
        return when {
            lower.endsWith(".mp4") -> "video/mp4"
            lower.endsWith(".mkv") -> "video/x-matroska"
            lower.endsWith(".webm") -> "video/webm"
            lower.endsWith(".m4a") -> "audio/mp4"
            lower.endsWith(".mp3") -> "audio/mpeg"
            lower.endsWith(".opus") -> "audio/opus"
            lower.endsWith(".ogg") -> "audio/ogg"
            lower.endsWith(".flac") -> "audio/flac"
            lower.endsWith(".wav") -> "audio/wav"
            lower.endsWith(".aac") -> "audio/aac"
            lower.endsWith(".jpg") || lower.endsWith(".jpeg") -> "image/jpeg"
            lower.endsWith(".png") -> "image/png"
            lower.endsWith(".gif") -> "image/gif"
            lower.endsWith(".webp") -> "image/webp"
            else -> "application/octet-stream"
        }
    }

    fun saveToDownloads(
        context: Context,
        tempPath: String,
        displayName: String,
        customSubdir: String = ""
    ): String {
        val tempFile = File(tempPath)
        if (!tempFile.exists()) return tempPath

        val appCtx = context.applicationContext
        val safeSubdir = AppPreferences.sanitizeSubdir(customSubdir)
        return try {
            val realExt = tempFile.extension.lowercase(Locale.ROOT)
            val safeDisplay = sanitizeFileName(displayName)
            val nameWithType = if (realExt.isNotEmpty() && !safeDisplay.endsWith(".$realExt", ignoreCase = true)) {
                "$safeDisplay.$realExt"
            } else {
                safeDisplay
            }
            val mimeType = mimeTypeForName(nameWithType)

            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q) {
                val relPath = if (safeSubdir.isNotEmpty()) {
                    "${Environment.DIRECTORY_DOWNLOADS}/$safeSubdir"
                } else {
                    Environment.DIRECTORY_DOWNLOADS
                }
                val values = ContentValues().apply {
                    put(MediaStore.Downloads.DISPLAY_NAME, nameWithType)
                    put(MediaStore.Downloads.MIME_TYPE, mimeType)
                    put(MediaStore.Downloads.RELATIVE_PATH, relPath)
                    put(MediaStore.Downloads.IS_PENDING, 1)
                }
                val uri = appCtx.contentResolver.insert(MediaStore.Downloads.EXTERNAL_CONTENT_URI, values)
                    ?: return tempPath
                try {
                    val outStream = appCtx.contentResolver.openOutputStream(uri)
                        ?: throw IllegalStateException("Failed to open MediaStore output stream")
                    outStream.use { out ->
                        FileInputStream(tempFile).use { inp -> inp.copyTo(out) }
                    }
                    values.clear()
                    values.put(MediaStore.Downloads.IS_PENDING, 0)
                    appCtx.contentResolver.update(uri, values, null, null)
                    tempFile.delete()
                } catch (e: Exception) {
                    runCatching { appCtx.contentResolver.delete(uri, null, null) }
                    throw e
                }
                if (safeSubdir.isNotEmpty()) {
                    "/sdcard/Download/$safeSubdir/$nameWithType"
                } else {
                    "/sdcard/Download/$nameWithType"
                }
            } else {
                @Suppress("DEPRECATION")
                val baseDir = Environment.getExternalStoragePublicDirectory(Environment.DIRECTORY_DOWNLOADS)
                val targetDir = if (safeSubdir.isNotEmpty()) File(baseDir, safeSubdir) else baseDir
                if (!targetDir.exists()) targetDir.mkdirs()
                val outFile = File(targetDir, nameWithType)
                FileInputStream(tempFile).use { inp ->
                    outFile.outputStream().use { out -> inp.copyTo(out) }
                }
                tempFile.delete()
                outFile.absolutePath
            }
        } catch (e: Exception) {
            DownloadRepository.addLog("MediaStore save failed: ${e.message}, using original path")
            tempPath
        }
    }

    fun loadHistory(context: Context): List<HistoryItem> = synchronized(historyLock) {
        val appCtx = context.applicationContext
        val jsonStr = appCtx.getSharedPreferences(HISTORY_PREFS, Context.MODE_PRIVATE)
            .getString(KEY_ITEMS, "[]") ?: "[]"
        val list = mutableListOf<HistoryItem>()
        try {
            val arr = JSONArray(jsonStr)
            for (i in 0 until arr.length()) {
                val obj = arr.getJSONObject(i)
                list.add(
                    HistoryItem(
                        url = obj.optString("url"),
                        title = obj.optString("title"),
                        size = obj.optString("size"),
                        time = obj.optLong("time"),
                        path = obj.optString("path")
                    )
                )
            }
        } catch (_: Exception) {
        }
        _history.value = list.toList()
        list
    }

    fun addHistory(context: Context, item: HistoryItem): List<HistoryItem> = synchronized(historyLock) {
        val current = if (_history.value.isEmpty()) {
            loadHistory(context).toMutableList()
        } else {
            _history.value.toMutableList()
        }
        current.add(0, item)
        while (current.size > MAX_HISTORY) {
            current.removeAt(current.size - 1)
        }
        persistHistoryLocked(context.applicationContext, current)
        _history.value = current.toList()
        current
    }

    fun clearHistory(context: Context) = synchronized(historyLock) {
        persistHistoryLocked(context.applicationContext, emptyList())
        _history.value = emptyList()
    }

    private fun persistHistoryLocked(appCtx: Context, items: List<HistoryItem>) {
        val json = JSONArray()
        items.forEach { item ->
            val obj = JSONObject().apply {
                put("url", item.url)
                put("title", item.title)
                put("size", item.size)
                put("time", item.time)
                put("path", item.path)
            }
            json.put(obj)
        }
        appCtx.getSharedPreferences(HISTORY_PREFS, Context.MODE_PRIVATE)
            .edit()
            .putString(KEY_ITEMS, json.toString())
            .apply()
    }
}
