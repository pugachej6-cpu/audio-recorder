package com.example.recorder

import android.app.PendingIntent
import android.content.Intent
import android.os.Build
import android.service.quicksettings.Tile
import android.service.quicksettings.TileService

/** Плитка в шторке быстрых настроек: во время записи останавливает её, иначе открывает приложение. */
class RecordTileService : TileService() {

    override fun onStartListening() { refresh() }

    private fun refresh() {
        val t = qsTile ?: return
        val on = RecState.phase == "recording"
        t.state = if (on) Tile.STATE_ACTIVE else Tile.STATE_INACTIVE
        t.label = if (on) "Остановить запись" else "Запись"
        t.updateTile()
    }

    @Suppress("DEPRECATION")
    override fun onClick() {
        if (RecState.phase == "recording") {
            val cls = if (RecState.service == "audio") RecorderService::class.java else ScreenRecorderService::class.java
            startService(Intent(this, cls).setAction("stop"))
            refresh()
        } else {
            val i = Intent(this, MainActivity::class.java).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
            if (Build.VERSION.SDK_INT >= 34) {
                startActivityAndCollapse(PendingIntent.getActivity(this, 0, i, PendingIntent.FLAG_IMMUTABLE))
            } else {
                startActivityAndCollapse(i)
            }
        }
    }
}
