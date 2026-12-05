package com.a1m.glorybot

import android.annotation.SuppressLint
import android.app.Service
import android.content.Context
import android.content.Intent
import android.graphics.PixelFormat
import android.os.Build
import android.os.Handler
import android.os.IBinder
import android.os.Looper
import android.view.Gravity
import android.view.LayoutInflater
import android.view.MotionEvent
import android.view.View
import android.view.WindowManager
import android.view.inputmethod.InputMethodManager
import android.widget.Button
import android.widget.EditText
import android.widget.LinearLayout
import android.widget.ScrollView
import android.widget.TextView
import org.json.JSONObject
import kotlin.math.abs

class FloatingOverlayService : Service() {

    companion object {
        @Volatile
        var isOverlayVisible: Boolean = false
    }

    private lateinit var windowManager: WindowManager
    private var rootView: View? = null
    private lateinit var params: WindowManager.LayoutParams

    private val handler = Handler(Looper.getMainLooper())
    private var isExpanded = false

    private lateinit var layoutBubble: LinearLayout
    private lateinit var layoutPanel: LinearLayout
    private lateinit var tvBubbleBadge: TextView
    private lateinit var tvFloatStats: TextView
    private lateinit var tvFloatLog: TextView
    private lateinit var tvFloatPrompt: TextView
    private lateinit var svFloatLog: ScrollView
    private lateinit var etFloatInput: EditText

    private val refreshTask = object : Runnable {
        override fun run() {
            updateLiveOverlay()
            handler.postDelayed(this, 1000L)
        }
    }

    override fun onCreate() {
        super.onCreate()
        isOverlayVisible = true
        windowManager = getSystemService(Context.WINDOW_SERVICE) as WindowManager
        setupOverlayView()
        handler.post(refreshTask)
    }

    @SuppressLint("ClickableViewAccessibility", "InflateParams")
    private fun setupOverlayView() {
        rootView = LayoutInflater.from(this).inflate(R.layout.overlay_floating, null)

        val overlayType = if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
            WindowManager.LayoutParams.TYPE_APPLICATION_OVERLAY
        } else {
            @Suppress("DEPRECATION")
            WindowManager.LayoutParams.TYPE_PHONE
        }

        params = WindowManager.LayoutParams(
            WindowManager.LayoutParams.WRAP_CONTENT,
            WindowManager.LayoutParams.WRAP_CONTENT,
            overlayType,
            WindowManager.LayoutParams.FLAG_NOT_FOCUSABLE,
            PixelFormat.TRANSLUCENT
        ).apply {
            gravity = Gravity.TOP or Gravity.START
            x = 24
            y = 220
        }

        val view = rootView!!
        layoutBubble = view.findViewById(R.id.layoutBubble)
        layoutPanel = view.findViewById(R.id.layoutPanel)
        tvBubbleBadge = view.findViewById(R.id.tvBubbleBadge)
        tvFloatStats = view.findViewById(R.id.tvFloatStats)
        tvFloatLog = view.findViewById(R.id.tvFloatLog)
        tvFloatPrompt = view.findViewById(R.id.tvFloatPrompt)
        svFloatLog = view.findViewById(R.id.svFloatLog)
        etFloatInput = view.findViewById(R.id.etFloatInput)

        // Draggable Bubble + Tap to Expand
        attachDragListener(layoutBubble, clickToExpand = true)
        // Draggable Top Bar when Expanded
        attachDragListener(view.findViewById(R.id.panelDragBar), clickToExpand = false)

        view.findViewById<Button>(R.id.btnFloatHide).setOnClickListener {
            setExpandedState(false)
        }

        view.findViewById<Button>(R.id.btnFloatClose).setOnClickListener {
            stopSelf()
        }

        etFloatInput.setOnFocusChangeListener { _, hasFocus ->
            if (hasFocus) {
                enableKeyboardFocus(true)
            }
        }
        etFloatInput.setOnClickListener {
            enableKeyboardFocus(true)
        }

        view.findViewById<Button>(R.id.btnFloatSend).setOnClickListener {
            val txt = etFloatInput.text.toString()
            etFloatInput.setText("")
            enableKeyboardFocus(false)
            Thread { BotForegroundService.sendCommand(this, txt) }.start()
        }

        view.findViewById<Button>(R.id.btnFloatEnter).setOnClickListener {
            enableKeyboardFocus(false)
            Thread { BotForegroundService.sendCommand(this, "") }.start()
        }

        val quickMap = mapOf(
            R.id.fBtn1 to "1",
            R.id.fBtnPlay to "play",
            R.id.fBtnStatus to "status",
            R.id.fBtnStop to "stopbot",
            R.id.fBtnYes to "y",
            R.id.fBtnMenu to "menu"
        )
        for ((btnId, cmd) in quickMap) {
            view.findViewById<Button>(btnId).setOnClickListener {
                Thread { BotForegroundService.sendCommand(this, cmd) }.start()
            }
        }

        windowManager.addView(view, params)
    }

    @SuppressLint("ClickableViewAccessibility")
    private fun attachDragListener(target: View, clickToExpand: Boolean) {
        var initX = 0
        var initY = 0
        var touchX = 0f
        var touchY = 0f
        var moved = false

        target.setOnTouchListener { _, event ->
            when (event.action) {
                MotionEvent.ACTION_DOWN -> {
                    initX = params.x
                    initY = params.y
                    touchX = event.rawX
                    touchY = event.rawY
                    moved = false
                    true
                }
                MotionEvent.ACTION_MOVE -> {
                    val dx = (event.rawX - touchX).toInt()
                    val dy = (event.rawY - touchY).toInt()
                    if (abs(dx) > 12 || abs(dy) > 12) {
                        moved = true
                    }
                    params.x = initX + dx
                    params.y = initY + dy
                    rootView?.let { windowManager.updateViewLayout(it, params) }
                    true
                }
                MotionEvent.ACTION_UP -> {
                    if (!moved && clickToExpand) {
                        setExpandedState(true)
                    }
                    true
                }
                else -> false
            }
        }
    }

    private fun setExpandedState(expand: Boolean) {
        isExpanded = expand
        if (expand) {
            layoutBubble.visibility = View.GONE
            layoutPanel.visibility = View.VISIBLE
        } else {
            enableKeyboardFocus(false)
            layoutPanel.visibility = View.GONE
            layoutBubble.visibility = View.VISIBLE
        }
        rootView?.let { windowManager.updateViewLayout(it, params) }
    }

    private fun enableKeyboardFocus(enable: Boolean) {
        val view = rootView ?: return
        if (enable) {
            params.flags = params.flags and WindowManager.LayoutParams.FLAG_NOT_FOCUSABLE.inv()
            windowManager.updateViewLayout(view, params)
            etFloatInput.requestFocus()
            val imm = getSystemService(Context.INPUT_METHOD_SERVICE) as InputMethodManager
            imm.showSoftInput(etFloatInput, InputMethodManager.SHOW_IMPLICIT)
        } else {
            val imm = getSystemService(Context.INPUT_METHOD_SERVICE) as InputMethodManager
            imm.hideSoftInputFromWindow(etFloatInput.windowToken, 0)
            params.flags = params.flags or WindowManager.LayoutParams.FLAG_NOT_FOCUSABLE
            windowManager.updateViewLayout(view, params)
        }
    }

    private fun updateLiveOverlay() {
        Thread {
            val raw = BotForegroundService.getSnapshotJson(this)
            try {
                val obj = JSONObject(raw)
                val glory = obj.optInt("glory", 0)
                val active = obj.optInt("active_workers", 0)
                val live = obj.optInt("live_matches", 0)
                val prompt = obj.optString("prompt", "")
                val arr = obj.optJSONArray("logs")
                val sb = StringBuilder()
                if (arr != null) {
                    val start = maxOf(0, arr.length() - 45)
                    for (i in start until arr.length()) {
                        sb.append(arr.getString(i)).append("
")
                    }
                }
                handler.post {
                    tvBubbleBadge.text = "$active/$live"
                    tvFloatStats.text = "A1M | Glory:$glory | Act:$active | Live:$live"
                    tvFloatPrompt.text = "> $prompt"
                    if (isExpanded) {
                        tvFloatLog.text = sb.toString()
                        svFloatLog.post { svFloatLog.fullScroll(View.FOCUS_DOWN) }
                    }
                }
            } catch (_: Exception) {
            }
        }.start()
    }

    override fun onDestroy() {
        isOverlayVisible = false
        handler.removeCallbacks(refreshTask)
        rootView?.let {
            try {
                windowManager.removeView(it)
            } catch (_: Exception) {
            }
        }
        rootView = null
        super.onDestroy()
    }

    override fun onBind(intent: Intent?): IBinder? = null
}
