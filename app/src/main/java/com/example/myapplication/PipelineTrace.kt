package com.example.myapplication

import android.os.Build
import android.os.Trace

object PipelineTrace {
    inline fun <T> section(name: String,block: ()->T): T {
        Trace.beginSection(name)
        return try { block() } finally { Trace.endSection() }
    }
    fun begin(name: String,cookie: Int) { if(Build.VERSION.SDK_INT>=29) Trace.beginAsyncSection(name,cookie) }
    fun end(name: String,cookie: Int) { if(Build.VERSION.SDK_INT>=29) Trace.endAsyncSection(name,cookie) }
    fun counter(name: String,value: Long) { if(Build.VERSION.SDK_INT>=29) Trace.setCounter(name,value) }
}
