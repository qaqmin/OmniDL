// OmniDL - Local Android Media Downloader
// Copyright (C) 2026 qaqmin <https://github.com/qaqmin/OmniDL>
// Licensed under GNU AGPL v3.0

package com.min0777.universaldownloader.download

import android.content.Context
import com.google.gson.Gson
import com.google.gson.reflect.TypeToken
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale
import java.util.UUID

enum class TaskStatus {
    QUEUED,
    RUNNING,
    COMPLETED,
    FAILED,
    CANCELLED
}

data class DownloadTask(
    val id: String = UUID.randomUUID().toString(),
    val url: String,
    val audioOnly: Boolean = false,
    val maxHeight: Int = 0,
    val status: TaskStatus = TaskStatus.QUEUED,
    val progress: Int = 0,
    val statusText: String = "",
    val outputPath: String? = null,
    val error: String? = null,
    val createdAt: Long = System.currentTimeMillis()
)

data class DownloadEngineState(
    val tasks: List<DownloadTask> = emptyList(),
    val activeTaskId: String? = null,
    val logs: List<String> = emptyList()
) {
    val activeTask: DownloadTask?
        get() = tasks.firstOrNull { it.id == activeTaskId }
            ?: tasks.firstOrNull { it.status == TaskStatus.RUNNING }

    val queuedCount: Int
        get() = tasks.count { it.status == TaskStatus.QUEUED }

    val failedCount: Int
        get() = tasks.count { it.status == TaskStatus.FAILED }
}

/**
 * Pure-JVM testable FIFO download queue state machine (zero Android framework dependencies).
 */
class DownloadQueueCore {
    private val lock = Any()
    private val tasks = mutableListOf<DownloadTask>()

    fun enqueue(url: String, audioOnly: Boolean = false, maxHeight: Int = 0): DownloadTask =
        synchronized(lock) {
            val task = DownloadTask(
                url = url.trim(),
                audioOnly = audioOnly,
                maxHeight = maxHeight,
                status = TaskStatus.QUEUED
            )
            tasks.add(task)
            task
        }

    fun enqueueBatch(
        urls: List<String>,
        audioOnly: Boolean = false,
        maxHeight: Int = 0
    ): List<DownloadTask> = synchronized(lock) {
        val added = mutableListOf<DownloadTask>()
        for (raw in urls) {
            val cleaned = raw.trim()
            if (cleaned.isEmpty()) continue
            val task = DownloadTask(
                url = cleaned,
                audioOnly = audioOnly,
                maxHeight = maxHeight,
                status = TaskStatus.QUEUED
            )
            tasks.add(task)
            added.add(task)
        }
        added
    }

    fun nextQueued(): DownloadTask? = synchronized(lock) {
        tasks.firstOrNull { it.status == TaskStatus.QUEUED }
    }

    fun markRunning(id: String, statusText: String = "Starting..."): DownloadTask? =
        synchronized(lock) {
            val idx = tasks.indexOfFirst { it.id == id }
            if (idx < 0) return null
            val updated = tasks[idx].copy(
                status = TaskStatus.RUNNING,
                progress = 0,
                statusText = statusText,
                error = null
            )
            tasks[idx] = updated
            updated
        }

    fun updateProgress(id: String, progress: Int, statusText: String): DownloadTask? =
        synchronized(lock) {
            val idx = tasks.indexOfFirst { it.id == id && it.status == TaskStatus.RUNNING }
            if (idx < 0) return null
            val updated = tasks[idx].copy(
                progress = progress.coerceIn(0, 100),
                statusText = statusText
            )
            tasks[idx] = updated
            updated
        }

    fun markCompleted(
        id: String,
        outputPath: String?,
        statusText: String = "Completed"
    ): DownloadTask? = synchronized(lock) {
        val idx = tasks.indexOfFirst { it.id == id }
        if (idx < 0) return null
        val updated = tasks[idx].copy(
            status = TaskStatus.COMPLETED,
            progress = 100,
            statusText = statusText,
            outputPath = outputPath,
            error = null
        )
        tasks[idx] = updated
        updated
    }

    fun markFailed(id: String, error: String): DownloadTask? = synchronized(lock) {
        val idx = tasks.indexOfFirst { it.id == id }
        if (idx < 0) return null
        val updated = tasks[idx].copy(
            status = TaskStatus.FAILED,
            statusText = "Failed",
            error = error
        )
        tasks[idx] = updated
        updated
    }

    fun cancelTask(id: String): DownloadTask? = synchronized(lock) {
        val idx = tasks.indexOfFirst { it.id == id }
        if (idx < 0) return null
        val current = tasks[idx]
        if (current.status != TaskStatus.QUEUED && current.status != TaskStatus.RUNNING) {
            return null
        }
        val updated = current.copy(
            status = TaskStatus.CANCELLED,
            statusText = "Cancelled"
        )
        tasks[idx] = updated
        updated
    }

    fun cancelActive(): DownloadTask? = synchronized(lock) {
        val active = tasks.firstOrNull { it.status == TaskStatus.RUNNING } ?: return null
        cancelTask(active.id)
    }

    fun retryTask(id: String): DownloadTask? = synchronized(lock) {
        val idx = tasks.indexOfFirst { it.id == id }
        if (idx < 0) return null
        val current = tasks[idx]
        if (current.status != TaskStatus.FAILED && current.status != TaskStatus.CANCELLED) {
            return null
        }
        val updated = current.copy(
            status = TaskStatus.QUEUED,
            progress = 0,
            statusText = "",
            error = null
        )
        tasks[idx] = updated
        updated
    }

    fun retryAllFailed(): List<DownloadTask> = synchronized(lock) {
        val retried = mutableListOf<DownloadTask>()
        for (i in tasks.indices) {
            if (tasks[i].status == TaskStatus.FAILED) {
                val updated = tasks[i].copy(
                    status = TaskStatus.QUEUED,
                    progress = 0,
                    statusText = "",
                    error = null
                )
                tasks[i] = updated
                retried.add(updated)
            }
        }
        retried
    }

    fun clearFinished(): Int = synchronized(lock) {
        val before = tasks.size
        tasks.removeAll {
            it.status == TaskStatus.COMPLETED ||
                it.status == TaskStatus.FAILED ||
                it.status == TaskStatus.CANCELLED
        }
        before - tasks.size
    }

    /**
     * On process restart, mark any previously RUNNING task as FAILED("Interrupted by system")
     * so the user can inspect or retry it with one tap.
     */
    fun recoverInterruptedTasks(): Int = synchronized(lock) {
        var recovered = 0
        for (i in tasks.indices) {
            if (tasks[i].status == TaskStatus.RUNNING) {
                tasks[i] = tasks[i].copy(
                    status = TaskStatus.FAILED,
                    statusText = "Failed",
                    error = "Interrupted by system"
                )
                recovered++
            }
        }
        recovered
    }

    fun snapshot(): List<DownloadTask> = synchronized(lock) { tasks.toList() }

    fun restore(items: List<DownloadTask>) = synchronized(lock) {
        tasks.clear()
        tasks.addAll(items)
    }
}

/**
 * Thread-safe singleton wrapping DownloadQueueCore with StateFlow, Gson persistence
 * in SharedPreferences("omnidl_queue_v1"), and a 200-line rolling log buffer.
 */
object DownloadRepository {
    private const val QUEUE_PREFS = "omnidl_queue_v1"
    private const val KEY_TASKS_JSON = "tasks_json"
    private const val MAX_LOGS = 200

    private val lock = Any()
    private val core = DownloadQueueCore()
    private val gson = Gson()
    private val logBuffer = mutableListOf<String>()

    @Volatile
    private var appContext: Context? = null

    @Volatile
    private var initialized = false

    private val _state = MutableStateFlow(DownloadEngineState())
    val state: StateFlow<DownloadEngineState> = _state.asStateFlow()

    fun init(context: Context) {
        synchronized(lock) {
            appContext = context.applicationContext
            if (initialized) return
            initialized = true
            val json = context.applicationContext
                .getSharedPreferences(QUEUE_PREFS, Context.MODE_PRIVATE)
                .getString(KEY_TASKS_JSON, null)
            if (!json.isNullOrBlank()) {
                try {
                    val type = object : TypeToken<List<DownloadTask>>() {}.type
                    val restored: List<DownloadTask>? = gson.fromJson(json, type)
                    if (restored != null) {
                        core.restore(restored)
                    }
                } catch (_: Exception) {
                    // Ignore malformed persisted queue JSON
                }
            }
            if (core.recoverInterruptedTasks() > 0) {
                persistLocked()
            }
            publishLocked()
        }
    }

    fun enqueue(url: String, audioOnly: Boolean = false, maxHeight: Int = 0): DownloadTask =
        synchronized(lock) {
            val task = core.enqueue(url, audioOnly, maxHeight)
            persistLocked()
            publishLocked()
            task
        }

    fun enqueueBatch(
        urls: List<String>,
        audioOnly: Boolean = false,
        maxHeight: Int = 0
    ): List<DownloadTask> = synchronized(lock) {
        val added = core.enqueueBatch(urls, audioOnly, maxHeight)
        if (added.isNotEmpty()) {
            persistLocked()
            publishLocked()
        }
        added
    }

    fun nextQueued(): DownloadTask? = synchronized(lock) { core.nextQueued() }

    fun markRunning(id: String, statusText: String = "Starting..."): DownloadTask? =
        synchronized(lock) {
            val updated = core.markRunning(id, statusText)
            if (updated != null) {
                persistLocked()
                publishLocked()
            }
            updated
        }

    fun updateProgress(id: String, progress: Int, statusText: String): DownloadTask? =
        synchronized(lock) {
            val updated = core.updateProgress(id, progress, statusText)
            if (updated != null) {
                publishLocked()
            }
            updated
        }

    fun markCompleted(
        id: String,
        outputPath: String?,
        statusText: String = "Completed"
    ): DownloadTask? = synchronized(lock) {
        val updated = core.markCompleted(id, outputPath, statusText)
        if (updated != null) {
            persistLocked()
            publishLocked()
        }
        updated
    }

    fun markFailed(id: String, error: String): DownloadTask? = synchronized(lock) {
        val updated = core.markFailed(id, error)
        if (updated != null) {
            persistLocked()
            publishLocked()
        }
        updated
    }

    fun cancelTask(id: String): DownloadTask? = synchronized(lock) {
        val updated = core.cancelTask(id)
        if (updated != null) {
            persistLocked()
            publishLocked()
        }
        updated
    }

    fun cancelActive(): DownloadTask? = synchronized(lock) {
        val updated = core.cancelActive()
        if (updated != null) {
            persistLocked()
            publishLocked()
        }
        updated
    }

    fun retryTask(id: String): DownloadTask? = synchronized(lock) {
        val updated = core.retryTask(id)
        if (updated != null) {
            persistLocked()
            publishLocked()
        }
        updated
    }

    fun retryAllFailed(): List<DownloadTask> = synchronized(lock) {
        val retried = core.retryAllFailed()
        if (retried.isNotEmpty()) {
            persistLocked()
            publishLocked()
        }
        retried
    }

    fun clearFinished(): Int = synchronized(lock) {
        val removed = core.clearFinished()
        if (removed > 0) {
            persistLocked()
            publishLocked()
        }
        removed
    }

    fun addLog(message: String) = synchronized(lock) {
        val ts = SimpleDateFormat("HH:mm:ss", Locale.US).format(Date())
        logBuffer.add("[$ts] $message")
        while (logBuffer.size > MAX_LOGS) {
            logBuffer.removeAt(0)
        }
        publishLocked()
    }

    fun clearLogs() = synchronized(lock) {
        logBuffer.clear()
        publishLocked()
    }

    private fun persistLocked() {
        val ctx = appContext ?: return
        val json = gson.toJson(core.snapshot())
        ctx.getSharedPreferences(QUEUE_PREFS, Context.MODE_PRIVATE)
            .edit()
            .putString(KEY_TASKS_JSON, json)
            .apply()
    }

    private fun publishLocked() {
        val snap = core.snapshot()
        val activeId = snap.firstOrNull { it.status == TaskStatus.RUNNING }?.id
        _state.value = DownloadEngineState(
            tasks = snap,
            activeTaskId = activeId,
            logs = logBuffer.toList()
        )
    }
}
