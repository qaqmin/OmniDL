// OmniDL - Local Android Media Downloader
// Copyright (C) 2026 qaqmin <https://github.com/qaqmin/OmniDL>
// Licensed under GNU AGPL v3.0

package com.min0777.universaldownloader

import java.util.concurrent.ExecutorService
import java.util.concurrent.Executors
import java.util.concurrent.RejectedExecutionException
import java.util.concurrent.TimeUnit
import java.util.concurrent.TimeoutException

/**
 * 按池隔离的超时守护（P2③：executorPoisoned 全局单标志不区分池——
 * detect 超时会 shutdownNow 掉健康 analyze 池，而 detect 池自身无重建路径。
 * 封装 Guard：每个池独立 poisoned 标志 + 独立重建，互不影响）。
 *
 * 超时返回 error JSON 且带 "timeout": true（P2②：MainActivity 靠它跳过
 * tryExtractImages 兜底，不再双吃第二个 25s）；挂死任务占死 single-thread
 * 池 → 标毒重建（shutdownNow 中断，后续调用换新线程；挂死中的 Chaquopy
 * 线程无法响应中断成为 daemon 泄漏线程，有界：每次超时+1，不阻进程退出）。
 *
 * P3-1: 文案接操作名词参数（opName）——下载池超时不该显示「识别超时」。
 * 纯 JVM 类（无 Android 依赖），可单测。
 */
class Guard(val poolName: String, private val opName: String = "识别") {
    @Volatile private var executor: ExecutorService = newPool()
    @Volatile private var poisoned = false

    private fun newPool(): ExecutorService = Executors.newSingleThreadExecutor { r ->
        Thread(r).apply { isDaemon = true; name = poolName }
    }

    private fun rebuild() {
        synchronized(this) {
            if (poisoned) {
                executor.shutdownNow()
                executor = newPool()
                poisoned = false
            }
        }
    }

    fun run(timeoutS: Long, fn: () -> String): String {
        var future: java.util.concurrent.Future<String>? = null
        return try {
            rebuild()
            future = executor.submit<String> { fn() }
            future!!.get(timeoutS, TimeUnit.SECONDS)
        } catch (e: TimeoutException) {
            future?.cancel(true)
            poisoned = true
            "{\"success\": false, \"timeout\": true, \"error\": \"" + opName + "超时（" + timeoutS + "s），请检查网络后重试\"}"
        } catch (e: InterruptedException) {
            future?.cancel(true)
            Thread.currentThread().interrupt()  // 恢复中断标志
            "{\"success\": false, \"error\": \"" + opName + "已中断\"}"
        } catch (e: RejectedExecutionException) {
            // 竞态窗口（标毒与 rebuild 之间池已关闭）→ 重建后重试一次
            synchronized(this) {
                executor.shutdownNow()
                executor = newPool()
                poisoned = false
            }
            try {
                future = executor.submit<String> { fn() }
                future!!.get(timeoutS, TimeUnit.SECONDS)
            } catch (te: TimeoutException) {
                future?.cancel(true)
                poisoned = true
                "{\"success\": false, \"timeout\": true, \"error\": \"" + opName + "超时（" + timeoutS + "s），请检查网络后重试\"}"
            } catch (ie: InterruptedException) {
                future?.cancel(true)
                Thread.currentThread().interrupt()
                "{\"success\": false, \"error\": \"" + opName + "已中断\"}"
            } catch (ex: Exception) {
                "{\"success\": false, \"error\": \"" + opName + "失败：" + jsonEscape(ex.message?.take(120) ?: "未知") + "\"}"
            }
        } catch (e: Exception) {
            // 消息经 jsonEscape，防字符串拼 JSON 产出非法 JSON 被解析时从本 catch 逃逸
            "{\"success\": false, \"error\": \"" + opName + "失败：" + jsonEscape(e.message?.take(120) ?: "未知") + "\"}"
        }
    }

    /**
     * 心跳式看门狗执行（下载专用）：fn 接收 onHeartbeat 回调，每次进度/活动
     * 调用刷新 lastBeat；看门狗线程每 [pollS] 检查——超过 [stallS] 无进度视为
     * 挂死（yt-dlp 卡死/网络黑洞），超过 [hardS] 硬顶兜底。避免固定硬顶误杀
     * 合法长下载（HLS 分段/多图逐张，只要在推进就不杀）。
     * 超时返回 error JSON（带 timeout/stall 字段），future.cancel(true) 中断。
     */
    fun runWatchdog(stallS: Long, hardS: Long, pollS: Long, fn: (onHeartbeat: () -> Unit) -> String): String {
        var future: java.util.concurrent.Future<String>?
        try {
            rebuild()
            val lastBeat = java.util.concurrent.atomic.AtomicLong(System.currentTimeMillis())
            future = executor.submit<String> { fn { lastBeat.set(System.currentTimeMillis()) } }
            var deadline = System.currentTimeMillis() + hardS * 1000
            while (true) {
                try {
                    return future!!.get(pollS, TimeUnit.SECONDS)
                } catch (te: TimeoutException) {
                    val now = System.currentTimeMillis()
                    val beating = now - lastBeat.get() <= stallS * 1000
                    if (!beating) {
                        future?.cancel(true)
                        poisoned = true
                        return "{\"success\": false, \"timeout\": true, \"stall\": true, \"error\": \"" + opName + "停滞超过" + stallS + "s 无进度，已中止（网络卡死或源不可达），请重试\""
                    }
                    if (now > deadline) {
                        future?.cancel(true)
                        poisoned = true
                        return "{\"success\": false, \"timeout\": true, \"error\": \"" + opName + "超时（硬顶" + hardS + "s），已中止\""
                    }
                    // 仍在推进 → 硬顶顺延（合法长下载只要在推进就不被 1800s 固定顶误杀）
                    deadline = now + hardS * 1000
                } catch (ie: InterruptedException) {
                    future?.cancel(true)
                    Thread.currentThread().interrupt()
                    return "{\"success\": false, \"error\": \"" + opName + "已中断\""
                }
            }
        } catch (e: RejectedExecutionException) {
            synchronized(this) {
                executor.shutdownNow()
                executor = newPool()
                poisoned = false
            }
            // 重建后重试一次（无心跳包装，纯硬顶）
            return run(hardS) { fn { } }
        } catch (e: Exception) {
            return "{\"success\": false, \"error\": \"" + opName + "失败：" + jsonEscape(e.message?.take(120) ?: "未知") + "\""
        }
    }

    /** 最小 JSON 字符串转义（消息含引号/换行时防 JSONException） */
    private fun jsonEscape(s: String): String {
        val sb = StringBuilder(s.length + 8)
        for (c in s) {
            when (c) {
                '\\' -> sb.append("\\\\")
                '"' -> sb.append("\\\"")
                '\n' -> sb.append("\\n")
                '\r' -> sb.append("\\r")
                '\t' -> sb.append("\\t")
                else -> if (c < ' ') sb.append("\\u%04x".format(c.code)) else sb.append(c)
            }
        }
        return sb.toString()
    }
}