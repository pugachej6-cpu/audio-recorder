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
import android.view.Gravity
import android.widget.*

class MainActivity : Activity() {
    private val RC_TREE = 1
    private val RC_CAPTURE = 2
    private val RC_PERM = 3

    private lateinit var folderText: TextView
    private lateinit var qualitySpinner: Spinner
    private lateinit var formatSpinner: Spinner
    private lateinit var btn: Button
    private lateinit var status: TextView
    private var treeUri: Uri? = null

    private val qualities = arrayOf("max", "high", "medium", "low")
    private val qualityLabels = arrayOf(
        "Максимальное (WAV: 96 кГц, float 32 бит)",
        "Высокое (WAV: 48 кГц, float 32 бит)",
        "Среднее (48 кГц, 16 бит)",
        "Низкое (44.1 кГц, 16 бит)"
    )
    private val formats = arrayOf("wav", "aac", "opus")
    private val formatLabels = arrayOf(
        "WAV — без потерь (большие файлы)",
        "AAC .m4a — сжатый, играет везде",
        "Opus .ogg — сжатый, лучший звук при малом размере"
    )

    override fun onCreate(b: Bundle?) {
        super.onCreate(b)
        val pad = (20 * resources.displayMetrics.density).toInt()
        val root = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            setPadding(pad, pad, pad, pad)
        }
        root.addView(TextView(this).apply { text = "Запись звука из любых приложений"; textSize = 20f })

        val pick = Button(this).apply { text = "Выбрать папку для записей" }
        folderText = TextView(this).apply { text = "Папка не выбрана" }
        qualitySpinner = Spinner(this).apply {
            adapter = ArrayAdapter(this@MainActivity, android.R.layout.simple_spinner_dropdown_item, qualityLabels)
        }
        formatSpinner = Spinner(this).apply {
            adapter = ArrayAdapter(this@MainActivity, android.R.layout.simple_spinner_dropdown_item, formatLabels)
        }
        btn = Button(this).apply { text = "● Начать запись" }
        status = TextView(this).apply { gravity = Gravity.START; setPadding(0, pad, 0, 0) }

        root.addView(pick); root.addView(folderText)
        root.addView(TextView(this).apply { text = "\nФормат файла:" })
        root.addView(formatSpinner)
        root.addView(TextView(this).apply { text = "\nКачество:" })
        root.addView(qualitySpinner)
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
            if (RecorderService.isRunning) {
                stopService(Intent(this, RecorderService::class.java)); refresh()
            } else if (treeUri == null) {
                Toast.makeText(this, "Сначала выберите папку", Toast.LENGTH_SHORT).show()
            } else askPermissions()
        }
    }

    override fun onResume() { super.onResume(); refresh() }

    private fun refresh() {
        btn.postDelayed({
            btn.text = if (RecorderService.isRunning) "■ Остановить и сохранить" else "● Начать запись"
            status.text = if (RecorderService.isRunning)
                "Идёт запись. Включите музыку/видео в любом приложении." else ""
        }, 300)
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
            val i = Intent(this, RecorderService::class.java).apply {
                putExtra("code", res); putExtra("data", data)
                putExtra("tree", treeUri.toString())
                putExtra("quality", qualities[qualitySpinner.selectedItemPosition])
                putExtra("format", formats[formatSpinner.selectedItemPosition])
            }
            startForegroundService(i); refresh()
        }
    }
}
