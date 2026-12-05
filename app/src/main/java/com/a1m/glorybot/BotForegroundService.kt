package com.a1m.glorybot

import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.app.Service
import android.content.Context
import android.content.Intent
import android.net.wifi.WifiManager
import android.os.Build
import android.os.IBinder
import android.os.PowerManager
import androidx.core.app.NotificationCompat
import com.chaquo.python.PyObject
import com.chaquo.python.Python
import com.chaquo.python.android.AndroidPlatform
import java.io.File

class BotForegroundService : Service() {

    companion object {
        const val CHANNEL_ID = "a1m_glory_engine_channel"
        const val NOTIF_ID = 1001
        const val ACTION_START = "com.a1m.glorybot.ACTION_START"
        const val ACTION_STOP = "com.a1m.glorybot.ACTION_STOP"

        @Volatile
        var isServiceRunning: Boolean = false

        fun ensurePythonStarted(context: Context): Python {
            if (!Python.isStarted()) {
                Python.start(AndroidPlatform(context.applicationContext))
            }
            return Python.getInstance()
        }

        fun getBridgeModule(context: Context): PyObject {
            val py = ensurePythonStarted(context)
            return py.getModule("a1m_bridge")
        }

        fun sendCommand(context: Context, cmd: String): Boolean {
            return try {
                val bridge = getBridgeModule(context)
                bridge.callAttr("send_command", cmd).toBoolean()
            } catch (e: Exception) {
                false
            }
        }

        fun getSnapshotJson(context: Context): String {
            return try {
                val bridge = getBridgeModule(context)
                bridge.callAttr("get_snapshot_json").toString()
            } catch (e: Exception) {
                "{\"running\":false,\"glory\":0,\"saved_count\":0,\"active_workers\":0,\"live_matches\":0,\"prompt\":\"Starting...\",\"logs\":[\"${e.message}\"]}"
            }
        }
    }

    private var wakeLock: PowerManager.WakeLock? = null
    private var wifiLock: WifiManager.WifiLock? = null

    override fun onCreate() {
        super.onCreate()
        createNotificationChannel()
        acquireLocks()
    }

    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
        if (intent?.action == ACTION_STOP) {
            try {
                getBridgeModule(this).callAttr("stop_engine")
            } catch (_: Exception) {
            }
            isServiceRunning = false
            stopForeground(STOP_FOREGROUND_REMOVE)
            stopSelf()
            return START_NOT_STICKY
        }

        isServiceRunning = true
        startForeground(NOTIF_ID, buildNotification("Engine active in background"))

        Thread {
            try {
                val dataDir = File(filesDir, "a1m_data").apply { mkdirs() }.absolutePath
                val bridge = getBridgeModule(this)
                bridge.callAttr("start_engine", dataDir)
            } catch (e: Exception) {
                e.printStackTrace()
            }
        }.start()

        return START_STICKY
    }

    override fun onDestroy() {
        isServiceRunning = false
        releaseLocks()
        super.onDestroy()
    }

    override fun onBind(intent: Intent?): IBinder? = null

    private fun acquireLocks() {
        try {
            val pm = getSystemService(Context.POWER_SERVICE) as PowerManager
            wakeLock = pm.newWakeLock(PowerManager.PARTIAL_WAKE_LOCK, "A1MGloryBot::EngineWakeLock").apply {
                setReferenceCounted(false)
                acquire()
            }
        } catch (_: Exception) {
        }
        try {
            val wm = applicationContext.getSystemService(Context.WIFI_SERVICE) as WifiManager
            @Suppress("DEPRECATION")
            wifiLock = wm.createWifiLock(WifiManager.WIFI_MODE_FULL_HIGH_PERF, "A1MGloryBot::WifiLock").apply {
                setReferenceCounted(false)
                acquire()
            }
        } catch (_: Exception) {
        }
    }

    private fun releaseLocks() {
        try {
            if (wakeLock?.isHeld == true) wakeLock?.release()
        } catch (_: Exception) {
        }
        try {
            if (wifiLock?.isHeld == true) wifiLock?.release()
        } catch (_: Exception) {
        }
    }

    private fun createNotificationChannel() {
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
            val channel = NotificationChannel(
                CHANNEL_ID,
                "A1M Glory Bot Background Service",
                NotificationManager.IMPORTANCE_LOW
            ).apply {
                description = "Keeps A1M Python automation running in background"
            }
            val nm = getSystemService(NotificationManager::class.java)
            nm.createNotificationChannel(channel)
        }
    }

    private fun buildNotification(text: String): Notification {
        val openIntent = Intent(this, MainActivity::class.java)
        val pendingOpen = PendingIntent.getActivity(
            this, 0, openIntent,
            PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE
        )

        val stopIntent = Intent(this, BotForegroundService::class.java).apply {
            action = ACTION_STOP
        }
        val pendingStop = PendingIntent.getService(
            this, 1, stopIntent,
            PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE
        )

        return NotificationCompat.Builder(this, CHANNEL_ID)
            .setContentTitle("A1M Glory Bot Running")
            .setContentText(text)
            .setSmallIcon(android.R.drawable.ic_media_play)
            .setOngoing(true)
            .setContentIntent(pendingOpen)
            .addAction(android.R.drawable.ic_media_pause, "STOP ALL", pendingStop)
            .build()
    }
}
