package com.a1m.glorybot

import android.Manifest
import android.annotation.SuppressLint
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.net.Uri
import android.os.Build
import android.os.Bundle
import android.os.Handler
import android.os.Looper
import android.os.PowerManager
import android.provider.Settings
import android.view.View
import android.view.inputmethod.EditorInfo
import android.widget.Button
import android.widget.EditText
import android.widget.ScrollView
import android.widget.TextView
import android.widget.Toast
import androidx.appcompat.app.AppCompatActivity
import androidx.core.app.ActivityCompat
import androidx.core.content.ContextCompat
import org.json.JSONObject

class MainActivity : AppCompatActivity() {

    private val handler = Handler(Looper.getMainLooper())

    private lateinit var tvEngineBadge: TextView
    private lateinit var tvStatGlory: TextView
    private lateinit var tvStatSaved: TextView
    private lateinit var tvStatWorkers: TextView
    private lateinit var tvStatMatches: TextView
    private lateinit var tvTerminalLog: TextView
    private lateinit var tvPromptHint: TextView
    private lateinit var svTerminal: ScrollView
    private lateinit var etCommand: EditText

    private val pollRunnable = object : Runnable {
        override fun run() {
            refreshDashboard()
            handler.postDelayed(this, 900L)
        }
    }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        setContentView(R.layout.activity_main)

        tvEngineBadge = findViewById(R.id.tvEngineBadge)
        tvStatGlory = findViewById(R.id.tvStatGlory)
        tvStatSaved = findViewById(R.id.tvStatSaved)
        tvStatWorkers = findViewById(R.id.tvStatWorkers)
        tvStatMatches = findViewById(R.id.tvStatMatches)
        tvTerminalLog = findViewById(R.id.tvTerminalLog)
        tvPromptHint = findViewById(R.id.tvPromptHint)
        svTerminal = findViewById(R.id.svTerminal)
        etCommand = findViewById(R.id.etCommand)

        requestNotificationPermissionIfNeeded()
        startBackgroundEngine()

        findViewById<Button>(R.id.btnStartBg).setOnClickListener {
            startBackgroundEngine()
            Toast.makeText(this, "Background Engine Started", Toast.LENGTH_SHORT).show()
        }

        findViewById<Button>(R.id.btnFloating).setOnClickListener {
            toggleFloatingOverlay()
        }

        findViewById<Button>(R.id.btnBattery).setOnClickListener {
            requestBatteryExemption()
        }

        findViewById<Button>(R.id.btnSendCmd).setOnClickListener {
            submitInputBox()
        }

        findViewById<Button>(R.id.btnEnterCmd).setOnClickListener {
            dispatchCmd("")
        }

        etCommand.setOnEditorActionListener { _, actionId, _ ->
            if (actionId == EditorInfo.IME_ACTION_SEND || actionId == EditorInfo.IME_ACTION_DONE) {
                submitInputBox()
                true
            } else {
                false
            }
        }

        val buttonCommands = mapOf(
            R.id.cmdGen to "gen",
            R.id.cmdList to "list",
            R.id.cmdGuildInfo to "guildinfo",
            R.id.cmdCycle to "cycle",
            R.id.cmdGuild to "guild",
            R.id.cmdPlay to "play",
            R.id.cmdMatch to "match",
            R.id.cmdCheck to "check",
            R.id.cmdAdd to "add",
            R.id.cmdGuide to "guide",
            R.id.cmdQuick to "quick",
            R.id.cmdStopBot to "stopbot",
            R.id.cmdYes to "y",
            R.id.cmdNo to "n",
            R.id.cmdAll to "all",
            R.id.cmd2050 to "2050",
            R.id.cmdMenu to "menu",
            R.id.cmdStatus to "status",
            R.id.cmdClear to "clear"
        )
        for ((id, cmd) in buttonCommands) {
            findViewById<Button>(id).setOnClickListener {
                dispatchCmd(cmd)
            }
        }
    }

    override fun onResume() {
        super.onResume()
        handler.post(pollRunnable)
    }

    override fun onPause() {
        handler.removeCallbacks(pollRunnable)
        super.onPause()
    }

    private fun startBackgroundEngine() {
        val intent = Intent(this, BotForegroundService::class.java).apply {
            action = BotForegroundService.ACTION_START
        }
        ContextCompat.startForegroundService(this, intent)
    }

    private fun toggleFloatingOverlay() {
        if (!Settings.canDrawOverlays(this)) {
            Toast.makeText(
                this,
                "Please allow 'Display over other apps' for A1M Glory Bot",
                Toast.LENGTH_LONG
            ).show()
            val intent = Intent(
                Settings.ACTION_MANAGE_OVERLAY_PERMISSION,
                Uri.parse("package:$packageName")
            )
            startActivity(intent)
            return
        }
        val svcIntent = Intent(this, FloatingOverlayService::class.java)
        if (FloatingOverlayService.isOverlayVisible) {
            stopService(svcIntent)
            Toast.makeText(this, "Floating Icon Closed", Toast.LENGTH_SHORT).show()
        } else {
            startService(svcIntent)
            Toast.makeText(this, "Floating Icon Active", Toast.LENGTH_SHORT).show()
        }
    }

    @SuppressLint("BatteryLife")
    private fun requestBatteryExemption() {
        try {
            val pm = getSystemService(Context.POWER_SERVICE) as PowerManager
            if (!pm.isIgnoringBatteryOptimizations(packageName)) {
                val intent = Intent(Settings.ACTION_REQUEST_IGNORE_BATTERY_OPTIMIZATIONS).apply {
                    data = Uri.parse("package:$packageName")
                }
                startActivity(intent)
            } else {
                Toast.makeText(this, "Already set to Unrestricted (No-Kill)!", Toast.LENGTH_SHORT).show()
            }
        } catch (_: Exception) {
            startActivity(Intent(Settings.ACTION_IGNORE_BATTERY_OPTIMIZATION_SETTINGS))
        }
    }

    private fun requestNotificationPermissionIfNeeded() {
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU) {
            if (ContextCompat.checkSelfPermission(this, Manifest.permission.POST_NOTIFICATIONS)
                != PackageManager.PERMISSION_GRANTED
            ) {
                ActivityCompat.requestPermissions(
                    this,
                    arrayOf(Manifest.permission.POST_NOTIFICATIONS),
                    101
                )
            }
        }
    }

    private fun submitInputBox() {
        val text = etCommand.text.toString()
        etCommand.setText("")
        dispatchCmd(text)
    }

    private fun dispatchCmd(cmd: String) {
        if (!BotForegroundService.isServiceRunning) {
            startBackgroundEngine()
        }
        Thread {
            BotForegroundService.sendCommand(this, cmd)
        }.start()
    }

    private fun refreshDashboard() {
        Thread {
            val raw = BotForegroundService.getSnapshotJson(this)
            try {
                val obj = JSONObject(raw)
                val running = obj.optBoolean("running", false)
                val glory = obj.optInt("glory", 0)
                val saved = obj.optInt("saved_count", 0)
                val active = obj.optInt("active_workers", 0)
                val live = obj.optInt("live_matches", 0)
                val prompt = obj.optString("prompt", "Main Hub")
                val arr = obj.optJSONArray("logs")
                val sb = StringBuilder()
                if (arr != null) {
                    for (i in 0 until arr.length()) {
                        sb.append(arr.getString(i)).append("
")
                    }
                }
                handler.post {
                    tvEngineBadge.text = if (running) "RUNNING" else "STARTING"
                    tvStatGlory.text = glory.toString()
                    tvStatSaved.text = saved.toString()
                    tvStatWorkers.text = active.toString()
                    tvStatMatches.text = live.toString()
                    tvPromptHint.text = "Prompt: $prompt"
                    tvTerminalLog.text = sb.toString()
                    svTerminal.post { svTerminal.fullScroll(View.FOCUS_DOWN) }
                }
            } catch (_: Exception) {
            }
        }.start()
    }
}
