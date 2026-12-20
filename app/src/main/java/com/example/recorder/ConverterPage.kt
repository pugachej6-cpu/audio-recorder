package com.example.recorder

import android.app.Activity
import android.content.Intent
import android.net.Uri
import android.view.View
import android.widget.ProgressBar
import java.io.File

/** Вкладка «Конвертер»: любые аудио и видео файлы в любой формат, разрешение и качество. */
class ConverterPage(private val host: Host) {
    private val ui = host.ui
    val view = ui.vbox()
    private val files = ArrayList<Uri>()
    private val listText = ui.text("Файлы не выбраны", 14f)
    private val panel = SettingsPanel(ui, showRate = true, showFps = false, showSpeed = false, prefs = host.activity.getSharedPreferences("p", android.content.Context.MODE_PRIVATE), key = "converter")
    private val modeGroup = ui.toggle(
        listOf(Triple("audio", "Только звук (вытащить из видео)", "purple"), Triple("video", "Видео (конвертировать)", "blue")),
        perRow = 1, onChange = { applyMode() })
    private val progress = ProgressBar(host.activity, null, android.R.attr.progressBarStyleHorizontal).apply { isIndeterminate = true; visibility = View.GONE }
    private val status = ui.text("", 14f)
    private val log = ui.text("", 13f)
    private val btn = ui.button("Конвертировать", "green", sizeSp = 18f, heightDp = 56)

    init {
        view.addView(ui.text("Любые аудио и видео файлы (всё, что понимает ffmpeg).", 14f, true))
        val add = ui.button("Добавить файлы…", "purple")
        add.setOnClickListener { pick() }
        view.addView(add, ui.lp(MATCH, WRAP, top = 8))
        view.addView(listText, ui.lp(MATCH, WRAP, top = 6))
        val clear = ui.button("Очистить список", "white")
        clear.setOnClickListener { files.clear(); refresh() }
        view.addView(clear, ui.lp(MATCH, WRAP, top = 4))
        view.addView(FolderBar(host).view)
        view.addView(ui.section("Что получить")); view.addView(modeGroup)
        view.addView(panel.view)
        view.addView(btn, ui.lp(MATCH, WRAP, top = 14)); btn.setOnClickListener { convert() }
        view.addView(progress, ui.lp(MATCH, WRAP, top = 6))
        view.addView(status, ui.lp(MATCH, WRAP, top = 6)); view.addView(log)
        applyMode()
    }

    fun onEncodersReady() = panel.refreshAvailability()

    private fun applyMode() { panel.showVideo(modeGroup.value == "video") }

    private fun refresh() {
        listText.text = if (files.isEmpty()) "Файлы не выбраны"
        else "Выбрано файлов: ${files.size}\n" + files.joinToString("\n") { "• " + host.displayName(it) }
    }

    private fun pick() {
        val i = Intent(Intent.ACTION_OPEN_DOCUMENT).addCategory(Intent.CATEGORY_OPENABLE).setType("*/*")
            .putExtra(Intent.EXTRA_ALLOW_MULTIPLE, true)
        host.startForResult(i) { res, data ->
            if (res == Activity.RESULT_OK && data != null) {
                val cd = data.clipData
                if (cd != null) for (k in 0 until cd.itemCount) files += cd.getItemAt(k).uri
                else data.data?.let { files += it }
                refresh()
            }
        }
    }

    private fun convert() {
        if (files.isEmpty()) { host.toast("Добавьте файлы"); return }
        if (host.treeUri() == null) { host.toast("Сначала выберите папку для результатов"); return }
        val cfg = panel.get(); val video = modeGroup.value == "video"; val list = files.toList()
        btn.isEnabled = false; progress.visibility = View.VISIBLE; log.text = ""
        Thread {
            var ok = 0
            Core.detectEncoders()
            list.forEachIndexed { i, uri ->
                val name = host.displayName(uri)
                host.uiThread { status.text = "[${i + 1}/${list.size}] $name…" }
                var line: String
                try {
                    val src = host.copyToCache(uri)
                    val outDir = File(host.tmpDir(), "out_conv").apply { mkdirs() }
                    val out = Core.convertFile(src, outDir, video, cfg, cfg.rate)
                    FileIo.saveToTree(host.activity, host.treeUri()!!, out)
                    line = "✓ $name → ${out.name}"; ok++
                    out.delete(); src.delete()
                } catch (e: Throwable) { AppLog.e("Сбой конвертации $name", e); line = "✗ $name: ${e.message}" }
                host.uiThread { log.text = log.text.toString() + line + "\n" }
            }
            val notes = Core.fallbackNotes(cfg, video)
            host.uiThread {
                btn.isEnabled = true; progress.visibility = View.GONE
                status.text = "Готово: $ok из ${list.size}" + if (notes.isEmpty()) "" else "\nЗамена: " + notes.joinToString("; ")
            }
        }.start()
    }
}
