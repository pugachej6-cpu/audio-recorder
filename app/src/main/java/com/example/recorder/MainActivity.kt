package com.example.recorder

import android.Manifest
import android.app.Activity
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.media.projection.MediaProjectionManager
import android.net.Uri
import android.os.Build
import android.os.Bundle
import android.util.DisplayMetrics
import android.view.Gravity
import android.widget.*

class MainActivity : Activity() {
    private val RC_TREE = 1
    private val RC_CAPTURE = 2
    private val RC_PERM = 3

    private lateinit var folderText: TextView
    private lateinit var modeSpinner: Spinner
    private lateinit var qualitySpinner: Spinner
    private lateinit var formatSpinner: Spinner
    private lateinit var resSpinner: Spinner
    private lateinit var fpsSpinner: Spinner
    private lateinit var vformatSpinner: Spinner
    private lateinit var btn: Button
    private lateinit var status: TextView
    private var treeUri: Uri? = null

    private val modes = arrayOf("audio", "screen_audio", "screen")
    private val modeLabels = arrayOf("Только звук", "Экран + звук", "Только экран (без звука)")

    private val qualities = arrayOf("max", "high", "medium", "low")
    private val qualityLabels = arrayOf(
        "Максимальное (звук WAV 96 кГц float; видео макс. битрейт)",
        "Высокое",
        "Среднее",
        "Низкое"
    )
    private val formats = arrayOf("wav", "aac", "opus")
    private val formatLabels = arrayOf(
        "WAV — без потерь (большие файлы)",
        "AAC .m4a — сжатый, играет везде",
        "Opus .ogg — сжатый, лучший звук при малом размере"
    )
    // стандартные разрешения по короткой стороне; 0 = как на экране
    private val resValues = intArrayOf(0, 2160, 1440, 1080, 720, 480, 360, 240)
    private val resLabels = arrayOf(
        "Как на экране", "2160p (4K)", "1440p (QHD)", "1080p (Full HD)",
        "720p (HD)", "480p", "360p", "240p"
    )
    private val fpsValues = intArrayOf(60, 50, 30, 25, 24, 15)
    private val vformats = arrayOf("h264", "h265", "vp9")
    private val vformatLabels = arrayOf(
        "MP4 · H.264 (играет везде)",
        "MP4 · H.265 / HEVC (меньше размер)",
        "WebM · VP9 (если поддерживает телефон)"
    )

    private fun spinner(items: Array<String>) = Spinner(this).apply {
        adapter = ArrayAdapter(this@MainActivity, android.R.layout.simple_spinner_dropdown_item, items)
    }

    private fun label(t: String) = TextView(this).apply { text = "\n$t" }

    override fun onCreate(b: Bundle?) {
        super.onCreate(b)
        val pad = (20 * resources.displayMetrics.density).toInt()
        val root = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            setPadding(pad, pad, pad, pad)
        }
        // торговая марка в левом верхнем углу
        root.addView(ImageView(this).apply {
            setImageResource(R.drawable.panacea_logo)
            adjustViewBounds = true
            scaleType = ImageView.ScaleType.FIT_START
            layoutParams = LinearLayout.LayoutParams(
                (130 * resources.displayMetrics.density).toInt(), LinearLayout.LayoutParams.WRAP_CONTENT)
        })
        root.addView(TextView(this).apply { text = "Запись звука и экрана"; textSize = 20f })

        val pick = Button(this).apply { text = "Выбрать папку для записей" }
        folderText = TextView(this).apply { text = "Папка не выбрана" }
        modeSpinner = spinner(modeLabels)
        qualitySpinner = spinner(qualityLabels)
        formatSpinner = spinner(formatLabels)
        resSpinner = spinner(resLabels).apply { setSelection(3) }
        fpsSpinner = spinner(Array(fpsValues.size) { "${fpsValues[it]} кадров/с" }).apply { setSelection(2) }
        vformatSpinner = spinner(vformatLabels)
        btn = Button(this).apply { text = "● Начать запись" }
        status = TextView(this).apply { gravity = Gravity.START; setPadding(0, pad, 0, 0) }

        root.addView(pick); root.addView(folderText)
        root.addView(label("Что записывать:")); root.addView(modeSpinner)
        root.addView(label("Качество:")); root.addView(qualitySpinner)
        root.addView(label("Формат звука (режим «Только звук»):")); root.addView(formatSpinner)
        root.addView(label("Разрешение видео:")); root.addView(resSpinner)
        root.addView(label("Частота кадров:")); root.addView(fpsSpinner)
        root.addView(label("Формат видео:")); root.addView(vformatSpinner)
        root.addView(btn); root.addView(status)
        setContentView(ScrollView(this).apply { addView(root) })

        val prefs = getSharedPreferences("p", Context.MODE_PRIVATE)
        prefs.getString("tree", null)?.let {
            treeUri = Uri.parse(it)
            if (contentResolver.persistedUriPermissions.any { p -> p.uri == treeUri }) {
                folderText.text = "Папка: " + treeUri!!.lastPathSegment
            } else treeUri = null
        }

        pick.setOnClickListener {
            val i = Intent(Intent.ACTION_OPEN_DOCUMENT_TREE).addFlags(
                Intent.FLAG_GRANT_READ_URI_PERMISSION or Intent.FLAG_GRANT_WRITE_URI_PERMISSION or
                    Intent.FLAG_GRANT_PERSISTABLE_URI_PERMISSION
            )
            startActivityForResult(i, RC_TREE)
        }
        btn.setOnClickListener {
            if (running()) {
                stopService(Intent(this, RecorderService::class.java))
                stopService(Intent(this, ScreenRecorderService::class.java))
                refresh()
            } else if (treeUri == null) {
                Toast.makeText(this, "Сначала выберите папку", Toast.LENGTH_SHORT).show()
            } else askPermissions()
        }
    }

    private fun running() = RecorderService.isRunning || ScreenRecorderService.isRunning

    override fun onResume() { super.onResume(); refresh() }

    private fun refresh() {
        btn.postDelayed({
            btn.text = if (running()) "■ Остановить и сохранить" else "● Начать запись"
            status.text = if (running())
                "Идёт запись. Включите музыку/видео в любом приложении." else ""
        }, 400)
    }

    private fun askPermissions() {
        val need = mutableListOf<String>()
        if (checkSelfPermission(Manifest.permission.RECORD_AUDIO) != PackageManager.PERMISSION_GRANTED)
            need += Manifest.permission.RECORD_AUDIO
        if (Build.VERSION.SDK_INT >= 33 &&
            checkSelfPermission(Manifest.permission.POST_NOTIFICATIONS) != PackageManager.PERMISSION_GRANTED)
            need += Manifest.permission.POST_NOTIFICATIONS
        if (need.isEmpty()) requestCapture() else requestPermissions(need.toTypedArray(), RC_PERM)
    }

    override fun onRequestPermissionsResult(code: Int, perms: Array<out String>, res: IntArray) {
        super.onRequestPermissionsResult(code, perms, res)
        if (checkSelfPermission(Manifest.permission.RECORD_AUDIO) == PackageManager.PERMISSION_GRANTED) requestCapture()
        else Toast.makeText(this, "Нужно разрешение на микрофон/запись звука", Toast.LENGTH_LONG).show()
    }

    private fun requestCapture() {
        val mpm = getSystemService(MediaProjectionManager::class.java)
        startActivityForResult(mpm.createScreenCaptureIntent(), RC_CAPTURE)
    }

    @Suppress("DEPRECATION")
    override fun onActivityResult(req: Int, res: Int, data: Intent?) {
        super.onActivityResult(req, res, data)
        if (req == RC_TREE && res == RESULT_OK && data?.data != null) {
            treeUri = data.data
            contentResolver.takePersistableUriPermission(
                treeUri!!, Intent.FLAG_GRANT_READ_URI_PERMISSION or Intent.FLAG_GRANT_WRITE_URI_PERMISSION)
            getSharedPreferences("p", Context.MODE_PRIVATE).edit().putString("tree", treeUri.toString()).apply()
            folderText.text = "Папка: " + treeUri!!.lastPathSegment
        } else if (req == RC_CAPTURE && res == RESULT_OK && data != null) {
            val mode = modes[modeSpinner.selectedItemPosition]
            val dm = DisplayMetrics()
            windowManager.defaultDisplay.getRealMetrics(dm)
            val svc = if (mode == "audio") RecorderService::class.java else ScreenRecorderService::class.java
            val i = Intent(this, svc).apply {
                putExtra("code", res); putExtra("data", data)
                putExtra("tree", treeUri.toString())
                putExtra("mode", mode)
                putExtra("quality", qualities[qualitySpinner.selectedItemPosition])
                putExtra("format", formats[formatSpinner.selectedItemPosition])
                putExtra("res", resValues[resSpinner.selectedItemPosition])
                putExtra("fps", fpsValues[fpsSpinner.selectedItemPosition])
                putExtra("vformat", vformats[vformatSpinner.selectedItemPosition])
                putExtra("sw", dm.widthPixels); putExtra("sh", dm.heightPixels); putExtra("dpi", dm.densityDpi)
            }
            startForegroundService(i); refresh()
        }
    }
}
