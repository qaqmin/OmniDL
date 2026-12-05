// OmniDL - Local Android Media Downloader
// Copyright (C) 2026 qaqmin <https://github.com/qaqmin/OmniDL>
// Licensed under GNU AGPL v3.0

package com.min0777.universaldownloader

import org.json.JSONObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test
import java.util.concurrent.RejectedExecutionException
import java.util.concurrent.atomic.AtomicBoolean

/**
 * Guard 纯 JVM 单测（③：4 条行为断言，无 Android 依赖）
 */
class GuardTest {

    /** ① 超时：timeout=true + error 文案 */
    @Test
    fun testTimeoutReturnsTimeoutFlag() {
        val g = Guard("test-timeout", opName = "下载")
        val r = g.run(1) {
            Thread.sleep(4000)
            "{\"success\": true}"
        }
        val s = r.toString()
        assertTrue(s.contains("\"timeout\": true"))
        assertTrue(s.contains("下载超时"))
    }

    /** ② 超时后换新线程成功（标毒重建，下一次调用恢复） */
    @Test
    fun testRecoversAfterTimeout() {
        val g = Guard("test-recover", opName = "识别")
        val r1 = g.run(1) {
            Thread.sleep(4000)
            "{\"success\": true}"
        }
        assertTrue(r1.toString().contains("\"timeout\": true"))
        // 下一次调用走重建后的新线程，正常返回
        val r2 = g.run(10) { "{\"success\": true, \"ok\": 1}" }
        val s2 = r2.toString()
        assertTrue(s2.contains("\"success\": true"))
        assertTrue(s2.contains("\"ok\": 1"))
    }

    /** ③ REE 竞态：池被外部 shutdownNow 后调用不吞成失败，重建重试成功 */
    @Test
    fun testRejectedExecutionRetries() {
        val g = Guard("test-ree", opName = "识别")
        // 真正触发 REE 分支：外部 shutdownNow 池 + 用尽排队 → submit 抛 REE
        // （先占满单线程池并关池，下一次 submit 必抛 RejectedExecutionException）
        g.run(10) { "{\"success\": true}" }
        // 反射关闭内部池，模拟竞态窗口（标毒与 rebuild 之间池已关闭）
        val f = Guard::class.java.getDeclaredField("executor")
        f.isAccessible = true
        @Suppress("UNCHECKED_CAST")
        val exec = f.get(g) as java.util.concurrent.ExecutorService
        exec.shutdownNow()
        // shutdownNow 后 submit 抛 REE → Guard 重建重试成功
        val r = g.run(10) { "{\"success\": true, \"recovered\": 1}" }
        val s = r.toString()
        assertTrue(s.contains("\"success\": true"))
        assertTrue(s.contains("\"recovered\": 1"))
    }

    /** ④ 池间互不影响：一个池超时标毒，另一池正常执行 */
    @Test
    fun testPoolsIndependent() {
        val g1 = Guard("test-pool-1", opName = "识别")
        val g2 = Guard("test-pool-2", opName = "下载")
        val ran = AtomicBoolean(false)
        val r1 = g1.run(1) { Thread.sleep(4000); "{}" }
        assertTrue(r1.toString().contains("\"timeout\": true"))
        // 另一池不受影响
        val r2 = g2.run(10) { ran.set(true); "{\"success\": true}" }
        assertTrue(r2.toString().contains("\"success\": true"))
        assertTrue(ran.get())
    }

    /** ⑤ runWatchdog：停滞判定——无心跳推进 2s 内判停滞中止 */
    @Test
    fun testWatchdogStall() {
        val g = Guard("test-wd-stall", opName = "下载")
        val r = g.runWatchdog(stallS = 1, hardS = 60, pollS = 1) { _ ->
            // 无心跳（模拟挂死：callAttr 无进度回调）
            Thread.sleep(5000)
            "{\"success\": true}"
        }
        val s = r.toString()
        assertTrue("应判停滞: $s", s.contains("\"stall\": true"))
        assertTrue(s.contains("停滞超过"))
    }

    /** ⑥ runWatchdog：有心跳推进不误杀（任务完成正常返回） */
    @Test
    fun testWatchdogHeartbeatSurvives() {
        val g = Guard("test-wd-beat", opName = "下载")
        val r = g.runWatchdog(stallS = 2, hardS = 60, pollS = 1) { heartbeat ->
            // 每 0.5s 刷一次心跳，共 3s（超过 stallS=2 但一直推进）
            repeat(6) {
                Thread.sleep(500)
                heartbeat()
            }
            "{\"success\": true, \"done\": 1}"
        }
        val s = r.toString()
        assertTrue("心跳推进不应被杀: $s", s.contains("\"success\": true"))
        assertTrue(s.contains("\"done\": 1"))
    }

    /** ⑦ runWatchdog：任务完成早于停滞判定，正常返回 */
    @Test
    fun testWatchdogCompletesNormally() {
        val g = Guard("test-wd-ok", opName = "下载")
        val r = g.runWatchdog(stallS = 10, hardS = 60, pollS = 1) { _ ->
            "{\"success\": true, \"quick\": 1}"
        }
        assertTrue(r.toString().contains("\"quick\": 1"))
    }
}
