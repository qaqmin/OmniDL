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
import android.os.Build
import android.os.IBinder
import androidx.core.app.NotificationCompat
import androidx.core.content.ContextCompat

/**
 * Foreground service that keeps active media downloads alive when the app moves
 * to the background and displays live download progress in the system tray.
 */
class DownloadService : Service() {

    override fun onBind(intent: Intent?): IBinder? = null

    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
        when (intent?.action) {
            ACTION_STOP -> {
                stopForeground(STOP_FOREGROUND_REMOVE)
                stopSelf()
                return START_NOT_STICKY
            }
            ACTION_START, ACTION_PROGRESS -> {
                val title = intent.getStringExtra(EXTRA_TITLE) ?: getString(R.string.notif_downloading)
                val pct = intent.getIntExtra(EXTRA_PCT, -1)
                val status = intent.getStringExtra(EXTRA_STATUS) ?: ""
                ensureChannel()
                val notif = buildNotification(title, pct, status)
                if (intent.action == ACTION_START) {
                    try {
                        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q) {
                            startForeground(NOTIF_ID, notif, ServiceInfo.FOREGROUND_SERVICE_TYPE_DATA_SYNC)
                        } else {
                            startForeground(NOTIF_ID, notif)
                        }
                    } catch (_: Exception) {
                        // Gracefully ignore if notification/FGS permission is denied on API 33+
                    }
                } else {
                    try {
                        val nm = getSystemService(Context.NOTIFICATION_SERVICE) as NotificationManager
                        nm.notify(NOTIF_ID, notif)
                    } catch (_: Exception) { }
                }
            }
        }
        return START_NOT_STICKY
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
        val contentText = when {
            status.isNotEmpty() && pct in 0..100 -> "$pct% · $status"
            pct in 0..100 -> "$pct%"
            status.isNotEmpty() -> status
            else -> getString(R.string.notif_downloading)
        }
        val builder = NotificationCompat.Builder(this, CHANNEL_ID)
            .setSmallIcon(R.mipmap.ic_launcher)
            .setContentTitle(title.take(60))
            .setContentText(contentText)
            .setContentIntent(pi)
            .setOngoing(true)
            .setOnlyAlertOnce(true)
            .setPriority(NotificationCompat.PRIORITY_LOW)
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
        private const val EXTRA_TITLE = "title"
        private const val EXTRA_PCT = "pct"
        private const val EXTRA_STATUS = "status"

        @Volatile
        private var lastUpdateMs = 0L

        fun start(context: Context, title: String) {
            try {
                val i = Intent(context, DownloadService::class.java).apply {
                    action = ACTION_START
                    putExtra(EXTRA_TITLE, title)
                }
                ContextCompat.startForegroundService(context, i)
            } catch (_: Exception) { }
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
            } catch (_: Exception) { }
        }

        fun stop(context: Context) {
            try {
                val i = Intent(context, DownloadService::class.java).apply {
                    action = ACTION_STOP
                }
                context.startService(i)
            } catch (_: Exception) { }
        }
    }
}
