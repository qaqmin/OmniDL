// OmniDL - Local Android Media Downloader
// Copyright (C) 2026 qaqmin <https://github.com/qaqmin/OmniDL>
// Licensed under GNU AGPL v3.0

package com.min0777.universaldownloader

import android.content.Intent
import android.net.Uri
import android.view.LayoutInflater
import android.widget.TextView
import androidx.appcompat.app.AlertDialog
import androidx.appcompat.app.AppCompatActivity
import org.json.JSONObject
import java.io.File
import java.net.HttpURLConnection
import java.net.URL

/**
 * About dialog and 3-channel resilient update checker (GitHub + Codeberg mirror).
 * Official Repository: https://github.com/qaqmin/OmniDL
 * Codeberg Mirror: https://codeberg.org/min09577/OmniDL
 */
object AboutBox {

    const val REPO_URL = "https://github.com/qaqmin/OmniDL"
    const val LATEST_URL = "$REPO_URL/releases/latest"
    const val API_URL = "https://api.github.com/repos/qaqmin/OmniDL/releases/latest"
    const val MIRROR_URL = "https://codeberg.org/min09577/OmniDL"
    const val MIRROR_LATEST_URL = "$MIRROR_URL/releases/latest"
    const val MIRROR_API_URL = "https://codeberg.org/api/v1/repos/min09577/OmniDL/releases/latest"
    const val AUTHOR = "qaqmin"

    data class UpdateCheckResult(val tag: String, val downloadUrl: String, val source: String)

    /** Startup / About dialog */
    fun show(activity: AppCompatActivity, isStartup: Boolean = false) {
        val view = LayoutInflater.from(activity).inflate(R.layout.dialog_about, null)
        val tvTag = view.findViewById<TextView>(R.id.tvAboutTag)
        tvTag.text = if (isStartup)
            "Free & Open Source · Star us on GitHub ⭐"
        else
            "This app is 100% free and open source. Never pay for it on any third-party store."

        AlertDialog.Builder(activity)
            .setView(view)
            .setPositiveButton("Update yt-dlp") { _, _ -> runYtdlpUpdate(activity) }
            .setNeutralButton("Check App Update") { _, _ -> checkUpdate(activity) }
            .setNegativeButton("Clear Cache") { _, _ -> clearAppCache(activity) }
            .show()
    }

    /** Open external URL */
    fun open(activity: AppCompatActivity, url: String) {
        try {
            activity.startActivity(Intent(Intent.ACTION_VIEW, Uri.parse(url)))
        } catch (_: Exception) { }
    }

    /** Check for updates across GitHub and Codeberg mirror */
    fun checkUpdate(activity: AppCompatActivity) {
        val local = try {
            activity.packageManager.getPackageInfo(activity.packageName, 0).versionName ?: ""
        } catch (_: Exception) { "" }

        Thread {
            val latest = fetchLatest()
            activity.runOnUiThread {
                if (latest == null) {
                    android.widget.Toast.makeText(
                        activity,
                        "Unable to reach GitHub or Codeberg (check network and try again)",
                        android.widget.Toast.LENGTH_LONG
                    ).show()
                    return@runOnUiThread
                }
                if (isNewer(latest.tag, local)) {
                    AlertDialog.Builder(activity)
                        .setTitle("New Version Available: ${latest.tag}")
                        .setMessage("Current version: $local\nSource: ${latest.source}\n\nOpen the release page to download?")
                        .setPositiveButton("Download") { _, _ -> open(activity, latest.downloadUrl) }
                        .setNegativeButton("Later", null)
                        .show()
                } else {
                    android.widget.Toast.makeText(
                        activity,
                        "Already up to date ($local)",
                        android.widget.Toast.LENGTH_SHORT
                    ).show()
                }
            }
        }.start()
    }

    /**
     * Fetch the latest release tag with 3-channel fallback:
     *   1. GitHub REST API (api.github.com)
     *   2. GitHub releases/latest 302 redirect
     *   3. Codeberg mirror REST API (codeberg.org/min09577/OmniDL)
     */
    private fun fetchLatest(): UpdateCheckResult? {
        // Channel 1: GitHub REST API
        try {
            val conn = URL(API_URL).openConnection() as HttpURLConnection
            conn.connectTimeout = 8000
            conn.readTimeout = 8000
            conn.setRequestProperty("User-Agent", "OmniDL-App ($REPO_URL)")
            if (conn.responseCode == 200) {
                val tag = JSONObject(conn.inputStream.bufferedReader().readText()).optString("tag_name", "")
                if (tag.isNotEmpty()) return UpdateCheckResult(tag, LATEST_URL, "GitHub")
            }
        } catch (e: Exception) {
            android.util.Log.d(TAG, "GitHub API failed: ${e.message}")
        }
        // Channel 2: GitHub web redirect
        try {
            val conn = URL(LATEST_URL).openConnection() as HttpURLConnection
            conn.connectTimeout = 8000
            conn.readTimeout = 8000
            conn.instanceFollowRedirects = true
            conn.setRequestProperty("User-Agent", "Mozilla/5.0 (Linux; Android 14)")
            if (conn.responseCode in 200..399) {
                Regex("releases/tag/([^/?#]+)").find(conn.url.toString())?.groupValues?.get(1)?.let {
                    return UpdateCheckResult(it, LATEST_URL, "GitHub")
                }
            }
        } catch (e: Exception) {
            android.util.Log.d(TAG, "GitHub redirect failed: ${e.message}")
        }
        // Channel 3: Codeberg mirror API
        try {
            val conn = URL(MIRROR_API_URL).openConnection() as HttpURLConnection
            conn.connectTimeout = 8000
            conn.readTimeout = 8000
            conn.setRequestProperty("User-Agent", "OmniDL-App ($REPO_URL)")
            if (conn.responseCode == 200) {
                val tag = JSONObject(conn.inputStream.bufferedReader().readText()).optString("tag_name", "")
                if (tag.isNotEmpty()) return UpdateCheckResult(tag, MIRROR_LATEST_URL, "Codeberg Mirror")
            }
        } catch (e: Exception) {
            android.util.Log.d(TAG, "Codeberg mirror failed: ${e.message}")
        }
        return null
    }

    private const val TAG = "OmniDL-Update"

    /** Semantic comparison: v2.0.1 vs 2.0.0 -> true. Parses the first 3-part numeric version. */
    fun isNewer(remote: String, local: String): Boolean {
        fun nums(s: String): List<Int> =
            Regex("(\\d+)\\.(\\d+)\\.(\\d+)").find(s)?.destructured?.let { (a, b, c) -> listOf(a.toInt(), b.toInt(), c.toInt()) } ?: listOf(0, 0, 0)
        val r = nums(remote); val l = nums(local)
        return r[0] > l[0] || (r[0] == l[0] && r[1] > l[1]) ||
               (r[0] == l[0] && r[1] == l[1] && r[2] > l[2])
    }

    /** Hot-update yt-dlp from PyPI with SHA-256 verification without reinstalling the APK. */
    /** Hot-update yt-dlp from PyPI with SHA-256 verification without reinstalling the APK. */
    fun runYtdlpUpdate(activity: AppCompatActivity) {
        android.widget.Toast.makeText(activity, "Checking latest yt-dlp on PyPI...", android.widget.Toast.LENGTH_SHORT).show()
        Thread {
            val res = PythonBridge.updateYtdlp()
            activity.runOnUiThread {
                val msg = if (res.optBoolean("success")) {
                    res.optString("message", "yt-dlp updated (${res.optString("version")})")
                } else {
                    res.optString("error", "yt-dlp update failed")
                }
                android.widget.Toast.makeText(activity, msg, android.widget.Toast.LENGTH_LONG).show()
            }
        }.start()
    }

    /** Safely remove leftover temporary download & merge cache files without touching saved gallery media. */
    fun clearAppCache(activity: AppCompatActivity) {
        if (activity is MainActivity) {
            activity.clearAppCache()
            return
        }
        Thread {
            var freed = 0L
            val targets = listOfNotNull(
                activity.cacheDir,
                File(activity.filesDir, "downloads"),
                activity.getExternalFilesDir(null)?.let { File(it, "downloads") }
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
            val mb = String.format("%.1f", freed / (1024.0 * 1024.0))
            activity.runOnUiThread {
                android.widget.Toast.makeText(activity, "Cache cleared ($mb MB freed)", android.widget.Toast.LENGTH_SHORT).show()
            }
        }.start()
    }
}
