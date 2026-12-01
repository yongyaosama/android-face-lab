package com.example.myapplication

enum class FramePolicy(val key: String,val label: String,val queueDepth: Int,val debugOnly: Boolean=false) {
    LATEST("latest","只取最新帧",1),
    BLOCK_ONE("block1","阻塞队列1",1),
    BLOCK_FOUR("block4","阻塞队列4",4),
    FIFO_BASELINE("fifo16","积压基线 FIFO16（调试）",16,true);

    companion object {
        const val BASELINE_LIMIT_MS=180_000L
        fun choices(debug: Boolean)=entries.filter { debug || !it.debugOnly }
    }
}

object FrameClock {
    /** Only REALTIME sensor clocks share the elapsedRealtimeNanos timebase. */
    fun ageMillis(sensorNs: Long,callbackNs: Long,realtime: Boolean): Double? {
        if(!realtime || sensorNs<=0L || callbackNs<sensorNs) return null
        return (callbackNs-sensorNs)/1e6
    }
}
