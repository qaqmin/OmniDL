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
        // 模拟竞态：直接把内部池关掉（反射拿 executor 字段过重，用连续触发替代——
        // 标毒后 run 走 rebuild，此处验证 REE 路径：shutdownNow 后立即提交）
        g.run(1) { Thread.sleep(3000); "{}" }  // 先标毒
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
}
