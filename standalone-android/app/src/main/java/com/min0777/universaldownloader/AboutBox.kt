// OmniDL - Local Android Media Downloader
// Copyright (C) 2026 qaqmin <https://github.com/qaqmin/OmniDL>
// Licensed under GNU AGPL v3.0

package com.min0777.universaldownloader

import android.content.Intent
import android.net.Uri
import android.view.LayoutInflater
import android.widget.TextView
import androidx.appcompat.app.AlertDialog
import org.json.JSONObject
import java.net.HttpURLConnection
import java.net.URL

/**
 * About dialog and in-app GitHub Release update checker.
 * Official Repository: https://github.com/qaqmin/OmniDL
 * Latest Release: https://github.com/qaqmin/OmniDL/releases/latest
 */
object AboutBox {

    const val REPO_URL = "https://github.com/qaqmin/OmniDL"
    const val LATEST_URL = "$REPO_URL/releases/latest"
    const val API_URL = "https://api.github.com/repos/qaqmin/OmniDL/releases/latest"
    const val AUTHOR = "qaqmin"

    /** Startup / About dialog */
    fun show(activity: MainActivity, isStartup: Boolean) {
        val view = LayoutInflater.from(activity).inflate(R.layout.dialog_about, null)
        val tvTag = view.findViewById<TextView>(R.id.tvAboutTag)
        tvTag.text = if (isStartup)
            "Free & Open Source · Star us on GitHub ⭐"
        else
            "This app is 100% free and open source. Never pay for it on any third-party store."

        AlertDialog.Builder(activity)
            .setView(view)
            .setPositiveButton("GitHub ⭐") { _, _ -> open(activity, REPO_URL) }
            .setNeutralButton("Check Updates") { _, _ -> checkUpdate(activity) }
            .setNegativeButton("Close", null)
            .show()
    }

    /** Open external URL */
    fun open(activity: MainActivity, url: String) {
        try {
            activity.startActivity(Intent(Intent.ACTION_VIEW, Uri.parse(url)))
        } catch (_: Exception) { }
    }

    /** Check for updates by comparing the latest GitHub release tag against local versionName */
    fun checkUpdate(activity: MainActivity) {
        val local = try {
            activity.packageManager.getPackageInfo(activity.packageName, 0).versionName ?: ""
        } catch (_: Exception) { "" }

        Thread {
            val latest = fetchLatest()
            activity.runOnUiThread {
                if (latest == null) {
                    android.widget.Toast.makeText(
                        activity,
                        "Unable to reach GitHub (check network and try again)",
                        android.widget.Toast.LENGTH_LONG
                    ).show()
                    return@runOnUiThread
                }
                if (isNewer(latest, local)) {
                    AlertDialog.Builder(activity)
                        .setTitle("New Version Available: $latest")
                        .setMessage("Current version: $local\n\nOpen the GitHub Release page to download?")
                        .setPositiveButton("Download") { _, _ -> open(activity, LATEST_URL) }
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
     * Fetch the latest release tag with dual-channel fallback:
     *   1. GitHub REST API (api.github.com)
     *   2. github.com releases/latest 302 redirect (extract tag from final URL)
     * Returns null if both fail.
     */
    private fun fetchLatest(): String? {
        // Channel 1: REST API
        try {
            val conn = URL(API_URL).openConnection() as HttpURLConnection
            conn.connectTimeout = 8000
            conn.readTimeout = 8000
            conn.setRequestProperty("User-Agent", "OmniDL-App (https://github.com/qaqmin/OmniDL)")
            val code = conn.responseCode
            android.util.Log.d(TAG, "api.github.com -> $code")
            if (code == 200) {
                val json = JSONObject(conn.inputStream.bufferedReader().readText())
                val tag = json.optString("tag_name", "")
                if (tag.isNotEmpty()) return tag
            }
        } catch (e: Exception) {
            android.util.Log.d(TAG, "api channel failed: ${e.message}")
        }
        // Channel 2: releases/latest redirect
        try {
            val conn = URL(LATEST_URL).openConnection() as HttpURLConnection
            conn.connectTimeout = 8000
            conn.readTimeout = 8000
            conn.instanceFollowRedirects = true
            conn.setRequestProperty("User-Agent", "Mozilla/5.0 (Linux; Android 14)")
            val code = conn.responseCode
            val finalUrl = conn.url.toString()
            android.util.Log.d(TAG, "github.com -> $code, final=$finalUrl")
            if (code in 200..399) {
                Regex("releases/tag/([^/?#]+)").find(finalUrl)?.groupValues?.get(1)?.let { return it }
            }
        } catch (e: Exception) {
            android.util.Log.d(TAG, "web channel failed: ${e.message}")
        }
        return null
    }

    private const val TAG = "OmniDL-Update"

    /** Semantic comparison: ai.1.0.5 vs ai.1.0.4 -> true. Parses the first 3-part numeric version. */
    fun isNewer(remote: String, local: String): Boolean {
        fun nums(s: String): List<Int> =
            Regex("(\\d+)\\.(\\d+)\\.(\\d+)").find(s)?.destructured?.let { (a, b, c) -> listOf(a.toInt(), b.toInt(), c.toInt()) } ?: listOf(0, 0, 0)
        val r = nums(remote); val l = nums(local)
        return r[0] > l[0] || (r[0] == l[0] && r[1] > l[1]) ||
               (r[0] == l[0] && r[1] == l[1] && r[2] > l[2])
    }
}
