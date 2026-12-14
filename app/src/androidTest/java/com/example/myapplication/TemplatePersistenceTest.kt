package com.example.myapplication

import androidx.test.platform.app.InstrumentationRegistry
import org.junit.Assert.*
import org.junit.Test
import java.io.File

class TemplatePersistenceTest {
    @Test fun syntheticTemplateSurvivesReloadRejectsSameNameAndDeletes() {
        val context=InstrumentationRegistry.getInstrumentation().targetContext
        val name="synthetic-store-test-${System.nanoTime()}.json"
        val file=File(context.noBackupFilesDir,name)
        try {
            val vector=FloatArray(512).apply { this[0]=1f }
            val initial=FaceTemplateStore(context,name)
            initial.add("Synthetic fixture",vector)
            val reloaded=FaceTemplateStore(context,name)
            assertEquals(1,reloaded.all().size)
            assertEquals(1f,FaceMath.cosine(vector,reloaded.all().single().embedding),0.00001f)
            try { reloaded.add("synthetic fixture",vector); fail("Same name must be rejected") }
            catch(expected: IllegalArgumentException) { }
            assertEquals(1,FaceTemplateStore(context,name).all().size)
            reloaded.delete("Synthetic fixture")
            assertTrue(FaceTemplateStore(context,name).all().isEmpty())
        } finally {
            file.delete(); File(file.path+".bak").delete(); File(file.path+".new").delete()
        }
    }
}
