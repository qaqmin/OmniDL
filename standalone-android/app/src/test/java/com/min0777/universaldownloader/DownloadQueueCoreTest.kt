// OmniDL - Local Android Media Downloader
// Copyright (C) 2026 qaqmin <https://github.com/qaqmin/OmniDL>
// Licensed under GNU AGPL v3.0

package com.min0777.universaldownloader

import com.min0777.universaldownloader.download.AppPreferences
import com.min0777.universaldownloader.download.DownloadQueueCore
import com.min0777.universaldownloader.download.MediaStoreSaver
import com.min0777.universaldownloader.download.TaskStatus
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

class DownloadQueueCoreTest {

    @Test
    fun testFifoEnqueueAndNextQueued() {
        val core = DownloadQueueCore()
        val t1 = core.enqueue("https://example.com/1", audioOnly = false, maxHeight = 1080)
        val t2 = core.enqueue("https://example.com/2", audioOnly = true, maxHeight = 0)

        assertEquals(t1.id, core.nextQueued()?.id)
        val running = core.markRunning(t1.id)
        assertNotNull(running)
        assertEquals(TaskStatus.RUNNING, running!!.status)

        core.updateProgress(t1.id, 55, "3.2 MB/s")
        assertEquals(55, core.snapshot().first { it.id == t1.id }.progress)

        core.markCompleted(t1.id, "/sdcard/Download/1.mp4")
        val next = core.nextQueued()
        assertNotNull(next)
        assertEquals(t2.id, next!!.id)
        assertTrue(next.audioOnly)
    }

    @Test
    fun testBatchEnqueueSkipsBlanks() {
        val core = DownloadQueueCore()
        val added = core.enqueueBatch(
            listOf("  https://example.com/a  ", "", "   ", "https://example.com/b"),
            audioOnly = false,
            maxHeight = 720
        )
        assertEquals(2, added.size)
        assertEquals("https://example.com/a", added[0].url)
        assertEquals("https://example.com/b", added[1].url)
        assertEquals(720, added[1].maxHeight)
    }

    @Test
    fun testCancelQueuedTask() {
        val core = DownloadQueueCore()
        val t1 = core.enqueue("https://example.com/1")
        val t2 = core.enqueue("https://example.com/2")
        core.markRunning(t1.id)

        val cancelled = core.cancelTask(t2.id)
        assertNotNull(cancelled)
        assertEquals(TaskStatus.CANCELLED, cancelled!!.status)
        assertNull(core.nextQueued())
    }

    @Test
    fun testCancelActiveTask() {
        val core = DownloadQueueCore()
        val t1 = core.enqueue("https://example.com/active")
        core.markRunning(t1.id)

        val cancelled = core.cancelActive()
        assertNotNull(cancelled)
        assertEquals(t1.id, cancelled!!.id)
        assertEquals(TaskStatus.CANCELLED, cancelled.status)
        assertNull(core.cancelActive())
    }

    @Test
    fun testRetryTaskAndRetryAllFailed() {
        val core = DownloadQueueCore()
        val t1 = core.enqueue("https://example.com/f1")
        val t2 = core.enqueue("https://example.com/f2")
        core.markRunning(t1.id)
        core.markFailed(t1.id, "Timeout")
        core.markRunning(t2.id)
        core.markFailed(t2.id, "HTTP 403")

        val single = core.retryTask(t1.id)
        assertNotNull(single)
        assertEquals(TaskStatus.QUEUED, single!!.status)
        assertNull(single.error)

        val rest = core.retryAllFailed()
        assertEquals(1, rest.size)
        assertEquals(t2.id, rest[0].id)
        assertEquals(TaskStatus.QUEUED, rest[0].status)
    }

    @Test
    fun testClearFinishedKeepsActiveAndQueued() {
        val core = DownloadQueueCore()
        val t1 = core.enqueue("https://example.com/1")
        val t2 = core.enqueue("https://example.com/2")
        val t3 = core.enqueue("https://example.com/3")

        core.markRunning(t1.id)
        core.markCompleted(t1.id, "/sdcard/Download/1.mp4")
        core.markRunning(t2.id)

        val removed = core.clearFinished()
        assertEquals(1, removed)
        val remaining = core.snapshot()
        assertEquals(2, remaining.size)
        assertEquals(listOf(t2.id, t3.id), remaining.map { it.id })
    }

    @Test
    fun testRecoverInterruptedTasksMarksRunningAsFailed() {
        val core = DownloadQueueCore()
        val t1 = core.enqueue("https://example.com/interrupted")
        core.markRunning(t1.id)

        val recovered = core.recoverInterruptedTasks()
        assertEquals(1, recovered)
        val updated = core.snapshot().first { it.id == t1.id }
        assertEquals(TaskStatus.FAILED, updated.status)
        assertEquals("Interrupted by system", updated.error)

        // Verify one-tap retry works right after recovery
        val retried = core.retryAllFailed()
        assertEquals(1, retried.size)
        assertEquals(TaskStatus.QUEUED, retried[0].status)
    }

    @Test
    fun testSnapshotRestoreAndSanitizeSubdir() {
        val core = DownloadQueueCore()
        val t1 = core.enqueue("https://example.com/persist", audioOnly = true, maxHeight = 480)
        val snap = core.snapshot()

        val restored = DownloadQueueCore()
        restored.restore(snap)
        assertEquals(1, restored.snapshot().size)
        assertEquals(t1.id, restored.snapshot()[0].id)

        assertEquals("", AppPreferences.sanitizeSubdir("  ..//\\\\  "))
        assertEquals("OmniDL", AppPreferences.sanitizeSubdir("/OmniDL\\"))
        assertEquals("cleanname", AppPreferences.sanitizeSubdir("clean:name*?<>|"))
    }

    @Test
    fun testMediaStoreSaverSanitizeAndMimeTypes() {
        assertEquals("video/mp4", MediaStoreSaver.mimeTypeForName("clip.mp4"))
        assertEquals("video/x-matroska", MediaStoreSaver.mimeTypeForName("movie.MKV"))
        assertEquals("video/webm", MediaStoreSaver.mimeTypeForName("stream.webm"))
        assertEquals("audio/mpeg", MediaStoreSaver.mimeTypeForName("song.mp3"))
        assertEquals("image/webp", MediaStoreSaver.mimeTypeForName("pic.webp"))

        assertEquals("OmniDL_media", MediaStoreSaver.sanitizeFileName("   ...  "))
        assertEquals("a_b_c", MediaStoreSaver.sanitizeFileName("a/b\\c"))
        assertEquals("safe_name", MediaStoreSaver.sanitizeFileName("safe:name"))
    }
}
