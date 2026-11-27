package com.example.myapplication

import android.graphics.Bitmap
import android.graphics.Color
import androidx.test.platform.app.InstrumentationRegistry
import org.json.JSONObject
import org.junit.Assert.*
import org.junit.Test

class PadParityTest {
    @Test fun androidOutputsMatchPythonForThreeSyntheticPatches() {
        val context=InstrumentationRegistry.getInstrumentation().targetContext
        val metadata=JSONObject(context.assets.open("minifasnet_v2.json").bufferedReader().use { it.readText() })
        val fixtures=metadata.getJSONArray("fixtures")
        PadDetector(context).use { model ->
            for(index in 0..2) {
                val reference=fixtures.getJSONObject(index)
                val patch=Bitmap.createBitmap(80,80,Bitmap.Config.ARGB_8888)
                try {
                    when(reference.getString("fixture")) {
                        "black" -> patch.eraseColor(Color.BLACK)
                        "gray" -> patch.eraseColor(Color.rgb(128,128,128))
                        "gradient" -> {
                            val pixels=IntArray(6400) { i ->
                                val x=i%80; val y=i/80
                                Color.rgb((x*3+y*5+142)%256,(x*3+y*5+71)%256,(x*3+y*5)%256)
                            }
                            patch.setPixels(pixels,0,80,0,0,80,80)
                        }
                    }
                    val actual=model.predictPatch(patch).probabilities
                    val expected=reference.getJSONArray("probabilities")
                    for(channel in 0..2) assertEquals(reference.getString("fixture"),expected.getDouble(channel).toFloat(),actual[channel],0.0002f)
                } finally { patch.recycle() }
            }
        }
    }
}
