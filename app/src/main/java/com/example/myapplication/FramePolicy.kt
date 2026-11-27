package com.example.myapplication

enum class FramePolicy(val key: String,val label: String,val queueDepth: Int) {
    LATEST("latest","只取最新帧",1),
    BLOCK_ONE("block1","阻塞队列1",1),
    BLOCK_FOUR("block4","阻塞队列4",4)
}

object FrameClock {
    /** Only REALTIME sensor clocks share the elapsedRealtimeNanos timebase. */
    fun ageMillis(sensorNs: Long,callbackNs: Long,realtime: Boolean): Double? {
        if(!realtime || sensorNs<=0L || callbackNs<sensorNs) return null
        return (callbackNs-sensorNs)/1e6
    }
}
