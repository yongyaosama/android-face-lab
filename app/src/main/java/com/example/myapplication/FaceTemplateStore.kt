package com.example.myapplication

import android.content.Context
import android.util.AtomicFile
import org.json.JSONArray
import org.json.JSONObject
import java.io.File

class FaceTemplateStore(context: Context, fileName: String = "face_templates_v1.json") {
    companion object {
        const val MODEL = "mbf-9cc6e4a75f0e2bf0-rgb112-127.5-l2-align-v1"
        const val DIMENSION = 512
    }
    data class Template(val name: String,val embedding: FloatArray)
    private val file=AtomicFile(File(context.noBackupFilesDir,fileName))
    private var templates: List<Template> = load()
    fun all(): List<Template> = templates
    fun add(name: String, embedding: FloatArray) {
        require(name.isNotBlank() && name.length<=40 && name.none { it.isISOControl() }) { "姓名需为1—40个正常字符" }
        require(templates.none { it.name.equals(name,ignoreCase=true) }) { "该姓名已注册，请先删除旧模板" }
        require(templates.size<50) { "教学版最多注册50个身份" }
        require(embedding.size==DIMENSION)
        save(templates+Template(name,FaceMath.normalize(embedding)))
    }
    fun delete(name: String) { save(templates.filterNot { it.name==name }) }
    private fun save(next: List<Template>) {
        val entries=JSONArray()
        next.forEach { template ->
            val values=JSONArray(); template.embedding.forEach { values.put(it.toDouble()) }
            entries.put(JSONObject().put("name",template.name).put("embedding",values))
        }
        val data=JSONObject().put("version",1).put("model",MODEL).put("templates",entries).toString().toByteArray(Charsets.UTF_8)
        val stream=file.startWrite()
        try { stream.write(data); file.finishWrite(stream) }
        catch(error: Exception) { file.failWrite(stream); throw error }
        templates=next
    }
    private fun load(): List<Template> {
        val bytes=try { file.openRead().use { it.readBytes() } } catch(error: java.io.FileNotFoundException) { return emptyList() }
        require(bytes.size<=2_000_000) { "模板文件过大" }
        val root=JSONObject(String(bytes,Charsets.UTF_8))
        require(root.getInt("version")==1 && root.getString("model")==MODEL) { "模板版本不兼容，不能直接复用其他模型的特征" }
        val entries=root.getJSONArray("templates")
        require(entries.length()<=50)
        val result=(0 until entries.length()).map { index ->
            val item=entries.getJSONObject(index)
            val name=item.getString("name")
            require(name.isNotBlank() && name.length<=40)
            val values=item.getJSONArray("embedding")
            require(values.length()==DIMENSION)
            val embedding=FloatArray(DIMENSION) { values.getDouble(it).toFloat() }
            Template(name,FaceMath.normalize(embedding))
        }
        require(result.map { it.name.lowercase(java.util.Locale.ROOT) }.distinct().size==result.size)
        return result
    }
}

