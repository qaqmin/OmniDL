// OmniDL - Local Android Media Downloader
// Copyright (C) 2026 qaqmin <https://github.com/qaqmin/OmniDL>
// Licensed under GNU AGPL v3.0

package com.min0777.universaldownloader

import android.media.MediaExtractor
import android.media.MediaMuxer
import com.arthenica.ffmpegkit.FFmpegKit
import com.arthenica.ffmpegkit.FFmpegKitConfig
import com.arthenica.ffmpegkit.ReturnCode
import java.io.File

/**
 * B 站双轨拼装器
 *
 * 主路径: FFmpegKit(-c copy) —— 无损 remux, fMP4/B站分片格式通吃
 * 降级:  MediaMuxer     —— 系统API, 只支持普通MP4; 失败时保底
 *
 * @param onProgress (pct 0-100, 文本) 合并阶段的进度（按输出文件估算不可行, 用时间脉冲上报）
 */
object MediaMerger {

    /**
     * @return 成功返回输出文件路径, 失败 null
     */
    fun remux(videoPath: String, audioPath: String, outPath: String,
              onProgress: ((Int, String) -> Unit)? = null): String? {
        onProgress?.invoke(5, "拼装中...")
        // 1) FFmpegKit 无损合并（fMP4 OK）
        val (ok, sessionLog) = runCatching {
            val session = FFmpegKit.execute(
                "-y -fflags +genpts -i \"${escape(videoPath)}\" -fflags +genpts -i \"${escape(audioPath)}\" " +
                "-c copy -movflags +faststart -avoid_negative_ts make_zero -map 0:v:0 -map 1:a:0 \"${escape(outPath)}\""
            )
            val all = session.allLogsAsString ?: ""
            val tail = if (all.length > 3000) all.substring(all.length - 3000) else all
            Pair(ReturnCode.isSuccess(session.returnCode), "RC=${session.returnCode} TAIL=$tail")
        }.getOrElse { e ->
            Pair(false, "EXC: ${e.message}")
        }
        android.util.Log.d("OmniDL-Merge", "ffmpeg rc=$ok log=$sessionLog")
        if (ok && File(outPath).length() > 0) {
            onProgress?.invoke(100, "完成")
            return outPath
        }
        onProgress?.invoke(50, "尝试系统拼装...")
        // 2) MediaMuxer 降级
        val fallback = remuxViaMediaMuxer(videoPath, audioPath, outPath)
        if (fallback != null) {
            onProgress?.invoke(100, "完成")
            return fallback
        }
        return null
    }

    private fun escape(p: String) = p.replace("\\", "\\\\").replace("\"", "\\\"")

    /**
     * Pixiv ugoira（动图）合成：concat 清单（含 per-frame duration）→ MP4。
     * 主路径: FFmpegKit concat demuxer（保真每帧延迟，末帧已由 Python 清单重复）
     * 降级:   固定帧率 pattern 输入（丢弃精确延迟，%06d.jpg 序列）
     * @return 成功返回输出文件路径, 失败 null（调用方保底保留帧图）
     */
    fun assembleUgoira(listPath: String, outPath: String,
                       onProgress: ((Int, String) -> Unit)? = null): String? {
        onProgress?.invoke(5, "合成动图...")
        val dir = File(listPath).parentFile
        // 编码器探测：ffmpeg-kit-main 默认构建无 gpl/libx264，运行时 -encoders 探测，
        // 有 libx264 用它（压缩率好），否则用内置 mpeg4（任何构建都存在）
        var encoder = "mpeg4"
        var encOpts = "-q:v 3"
        runCatching {
            val s = FFmpegKit.execute("-encoders")
            val out = s.allLogsAsString ?: ""
            if (out.contains(" libx264 ")) { encoder = "libx264"; encOpts = "-crf 20 -preset veryfast" }
        }
        android.util.Log.d("OmniDL-Merge", "ugoira encoder=$encoder")
        // 1) 主路径：concat demuxer（保真 per-frame duration）
        val (ok, sessionLog) = runCatching {
            val session = FFmpegKit.execute(
                "-y -f concat -safe 0 -i \"${escape(listPath)}\" " +
                "-c:v $encoder $encOpts -pix_fmt yuv420p -movflags +faststart -r 30 \"${escape(outPath)}\""
            )
            val all = session.allLogsAsString ?: ""
            val tail = if (all.length > 3000) all.substring(all.length - 3000) else all
            Pair(ReturnCode.isSuccess(session.returnCode), "RC=${session.returnCode} TAIL=$tail")
        }.getOrElse { e ->
            Pair(false, "EXC: ${e.message}")
        }
        android.util.Log.d("OmniDL-Merge", "ugoira concat rc=$ok log=$sessionLog")
        if (ok && File(outPath).length() > 0) {
            onProgress?.invoke(100, "完成")
            return outPath
        }
        // 2) 降级：固定帧率（丢弃精确延迟，帧序列 %06d 命名）。
        // 帧目录 = concat 清单首行 file 所在目录（downloader 解压到 dl_dir/UD_px_{id}_ugoira/，
        // 清单在 dl_dir/，parentFile 拿到的是 dl_dir → 降级 %06d 永远匹配 0 个文件）。
        // 扩展名按帧目录实际文件探测（pixiv 帧可为 png）。
        if (dir != null) {
            val framesDir = runCatching {
                File(listPath).readLines().firstOrNull { it.startsWith("file '") }
                    ?.removePrefix("file '")?.removeSuffix("'")
                    ?.let { File(it).parentFile }
            }.getOrNull() ?: dir
            val frameExt = framesDir.listFiles { f -> f.isFile }
                ?.firstOrNull { f -> f.extension.lowercase() in listOf("jpg", "jpeg", "png") }
                ?.extension?.lowercase() ?: "jpg"
            onProgress?.invoke(50, "尝试固定帧率合成...")
            val (ok2, log2) = runCatching {
                val session = FFmpegKit.execute(
                    "-y -framerate 10 -i \"${escape(File(framesDir, "%06d.$frameExt").absolutePath)}\" " +
                    "-c:v $encoder $encOpts -pix_fmt yuv420p -movflags +faststart \"${escape(outPath)}\""
                )
                Pair(ReturnCode.isSuccess(session.returnCode), "RC=${session.returnCode}")
            }.getOrElse { e ->
                Pair(false, "EXC: ${e.message}")
            }
            android.util.Log.d("OmniDL-Merge", "ugoira fallback rc=$ok2 log=$log2")
            if (ok2 && File(outPath).length() > 0) {
                onProgress?.invoke(100, "完成")
                return outPath
            }
        }
        try { File(outPath).delete() } catch (_: Exception) {}
        return null
    }

    /**
     * 单文件 TS → MP4 无损封装（HLS 管线产物：91porna/missav 单 ts 文件）。
     * remux 同款双轨：FFmpegKit -c copy → 失败 null（TS 无 MediaMuxer 直封路径）。
     * @return 成功返回输出文件路径, 失败 null
     */
    fun remuxSingleTs(tsPath: String, outPath: String,
              onProgress: ((Int, String) -> Unit)? = null): String? {
        onProgress?.invoke(5, "封装 MP4...")
        val (ok, sessionLog) = runCatching {
            val session = FFmpegKit.execute(
                "-y -fflags +genpts -i \"${escape(tsPath)}\" " +
                "-c copy -movflags +faststart -avoid_negative_ts make_zero \"${escape(outPath)}\""
            )
            val all = session.allLogsAsString ?: ""
            val tail = if (all.length > 3000) all.substring(all.length - 3000) else all
            Pair(ReturnCode.isSuccess(session.returnCode), "RC=${session.returnCode} TAIL=$tail")
        }.getOrElse { e ->
            Pair(false, "EXC: ${e.message}")
        }
        android.util.Log.d("OmniDL-Merge", "ts2mp4 rc=$ok log=$sessionLog")
        if (ok && File(outPath).length() > 0) {
            onProgress?.invoke(100, "完成")
            return outPath
        }
        return null
    }

    private fun remuxViaMediaMuxer(videoPath: String, audioPath: String, outPath: String): String? {
        val videoExtractor = MediaExtractor()
        val audioExtractor = MediaExtractor()
        var muxer: MediaMuxer? = null
        try {
            videoExtractor.setDataSource(videoPath)
            audioExtractor.setDataSource(audioPath)

            var videoTrack = -1
            for (i in 0 until videoExtractor.trackCount) {
                if (videoExtractor.getTrackFormat(i).getString("mime")?.startsWith("video/") == true) {
                    videoTrack = i; break
                }
            }
            var audioTrack = -1
            for (i in 0 until audioExtractor.trackCount) {
                if (audioExtractor.getTrackFormat(i).getString("mime")?.startsWith("audio/") == true) {
                    audioTrack = i; break
                }
            }
            if (videoTrack < 0 || audioTrack < 0) return null

            val vFmt = videoExtractor.getTrackFormat(videoTrack)
            val aFmt = audioExtractor.getTrackFormat(audioTrack)

            muxer = MediaMuxer(outPath, MediaMuxer.OutputFormat.MUXER_OUTPUT_MPEG_4)
            val vIdx = muxer.addTrack(vFmt)
            val aIdx = muxer.addTrack(aFmt)
            videoExtractor.selectTrack(videoTrack)
            audioExtractor.selectTrack(audioTrack)
            muxer.start()

            val maxBufferSize = maxOf(
                vFmt.getInteger(android.media.MediaFormat.KEY_MAX_INPUT_SIZE).coerceAtLeast(1 shl 20),
                if (aFmt.containsKey(android.media.MediaFormat.KEY_MAX_INPUT_SIZE))
                    aFmt.getInteger(android.media.MediaFormat.KEY_MAX_INPUT_SIZE) else 1 shl 20,
                4 shl 20
            )
            val buffer = java.nio.ByteBuffer.allocate(maxBufferSize)
            val info = android.media.MediaCodec.BufferInfo()

            while (true) {
                val size = videoExtractor.readSampleData(buffer, 0)
                if (size < 0) break
                info.offset = 0; info.size = size
                info.presentationTimeUs = videoExtractor.sampleTime
                info.flags = videoExtractor.sampleFlags
                muxer.writeSampleData(vIdx, buffer, info)
                videoExtractor.advance()
            }
            while (true) {
                val size = audioExtractor.readSampleData(buffer, 0)
                if (size < 0) break
                info.offset = 0; info.size = size
                info.presentationTimeUs = audioExtractor.sampleTime
                info.flags = audioExtractor.sampleFlags
                muxer.writeSampleData(aIdx, buffer, info)
                audioExtractor.advance()
            }
            muxer.stop()
            return outPath
        } catch (e: Exception) {
            try { File(outPath).delete() } catch (_: Exception) {}
            return null
        } finally {
            try { videoExtractor.release() } catch (_: Exception) {}
            try { audioExtractor.release() } catch (_: Exception) {}
            try { muxer?.release() } catch (_: Exception) {}
        }
    }
}
