package com.example.myapplication

import android.content.ComponentName
import android.content.Context
import android.content.Intent
import android.content.ServiceConnection
import android.graphics.Bitmap
import android.os.*
import androidx.test.platform.app.InstrumentationRegistry
import org.junit.Assert.*
import org.junit.Test
import java.io.ByteArrayOutputStream
import java.util.concurrent.CompletableFuture
import java.util.concurrent.TimeUnit

class IpcContractTest {
    @Test fun binderServiceHasIndependentPidAndReturnsTimedDetection() {
        val context=InstrumentationRegistry.getInstrumentation().targetContext
        val connected=CompletableFuture<Messenger>()
        val replies=java.util.concurrent.ConcurrentHashMap<Long,CompletableFuture<Bundle>>()
        val receiver=Messenger(Handler(Looper.getMainLooper()) { message ->
            replies.remove(message.data.getLong("id"))?.complete(Bundle(message.data)); true
        })
        val connection=object: ServiceConnection {
            override fun onServiceConnected(name: ComponentName,binder: IBinder) { connected.complete(Messenger(binder)) }
            override fun onServiceDisconnected(name: ComponentName) { }
        }
        assertTrue(context.bindService(Intent(context,AiInferenceService::class.java),connection,Context.BIND_AUTO_CREATE))
        try {
            val service=connected.get(5,TimeUnit.SECONDS)
            fun request(what: Int,id: Long,jpeg: ByteArray?=null): Bundle {
                val future=CompletableFuture<Bundle>(); replies[id]=future
                service.send(Message.obtain(null,what).apply {
                    replyTo=receiver
                    data=Bundle().apply { putLong("id",id); if(jpeg!=null) putByteArray("jpeg",jpeg); putInt("threads",2) }
                })
                return future.get(8,TimeUnit.SECONDS)
            }
            val pong=request(AiProtocol.PING,900001)
            assertTrue(pong.getInt("pid")>0)
            assertNotEquals(Process.myPid(),pong.getInt("pid"))
            val bitmap=Bitmap.createBitmap(320,320,Bitmap.Config.ARGB_8888)
            val jpeg=try { ByteArrayOutputStream().use { out -> bitmap.compress(Bitmap.CompressFormat.JPEG,90,out); out.toByteArray() } }
                finally { bitmap.recycle() }
            var result: Bundle?=null
            for(attempt in 0 until 20) {
                val reply=request(AiProtocol.FRAME,900002L+attempt,jpeg)
                if(reply.getString("error")=="busy") { Thread.sleep(50); continue }
                assertNull(reply.getString("error")); result=reply; break
            }
            assertNotNull("Service did not complete a frame",result)
            val reply=result!!
            assertEquals(pong.getInt("pid"),reply.getInt("pid"))
            assertTrue(reply.getInt("aiTid")>0)
            assertTrue(reply.getLong("receivedNs")<=reply.getLong("startedNs"))
            assertTrue(reply.getLong("startedNs")<=reply.getLong("finishedNs"))
            assertTrue(reply.getLong("finishedNs")<=reply.getLong("replyNs"))
            AiProtocol.getDetection(reply)
        } finally { context.unbindService(connection) }
    }
}
