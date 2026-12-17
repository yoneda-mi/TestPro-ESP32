# 時計、気圧、温度モニタ
#
# bmp280.py、ssd1306.pyをデバイスのルート(/)に転送する事 SSD1315でも使える
# 241218 NTPサーバから時刻を取得し、時計表示を追加
# 241219 gRtc, gOled, gBmpをグローバル変数にした。時刻合わせをやめている
# 241220 時刻合わせをすると、じばらくしてハングするので、
#        RTCが2000年だったら時刻合わせして、soft_resetするようにしてみた→廃止：いろいろやって解消した
# 250107 クラス化
# 250206 日付と月齢表示追加、レイアウト変更
# 261216 画面の焼き付きが起こるので、表示切替方式にした
import machine
from machine import Pin, SoftI2C, RTC
import time
import ntptime
import network
from bmp280 import *
from ssd1306 import SSD1306_I2C
import framebuf
import os
import gc
import math

# debug
DBG_GRP = 0     # グラフ表示ダミー HIST_TIMEも変更する
DBG_DSP = 0     # LCDダミー表示
#HIST_TIME = 1  # 履歴保存周期(s)
HIST_TIME = 300 # 履歴保存周期(s)

# 定数
WIFI_SSID = "decoXE75_Guest"
WIFI_PASS = "NextGuest0"
WIFI_WAIT = 30  # Wi-Fi接続待機時間(秒)
WIFI_RETRY = 5  # Wi-Fi接続リトライ回数
STS_OK = 0      # 正常終了
STS_NG = -1     # 異常終了

DO_LED1 = 14    # DOポートLED1
DO_LED2 = 12    # DOポートLED2
DO_I2C_SDA = 26 # DOポート I2C SDA
DO_I2C_SCL = 25 # DOポート I2C SCL


OLED_W = 128    # OLED幅
OLED_H = 64     # OLED高さ
GRP0 = 36       # グラフ0位置
GRPY = 12       # グラフY幅
GRPXMIN = 0     # グラフX座標最小
GRPXMAX = 127   # グラフX座標最大
GRPYMIN = GRP0 - GRPY     # グラフY座標最小
GRPYMAX = GRP0 + GRPY - 2 # グラフY座標最大(文字と重ならないように-2)
GRP_Y0_TMP = 25   # グラフ中心気温
GRP_Y0_PRS = 1015 # グラフ中心気圧
GRP_A_TMP = 5     # グラフ傾き気温
GRP_A_PRS = 1     # グラフ傾き気圧
MAX_DSP = 3       # 画面数

# モニタクラス
class Monitor:
    def __init__(self):
        self.dsp_no = 0         # 表示画面番号
        self.dsp_tm = 0         # 表示タイマ
        self.h_tmp = [0] * OLED_W # 気温履歴
        self.h_prs = [0] * OLED_W # 気圧履歴
        self.sum_cnt = 0        # 履歴集計カウンタ
        self.sum_tmp = 0.0      # 気温集計
        self.sum_prs = 0.0      # 気圧集計
        self.cnt_tim = 0        # 履歴保存カウンタ
        self.dbg_deg = 0        # デバッグ用角度
        
        self.weekday = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun'] # 曜日

        self.ptn_hPa = [        # hPa表示パターン
            '*---**-----',
            '*---*-*--*-',
            '***-**---**',
            '*-*-*---*-*',
            '*-*-*----**'
        ]
        
        self.ptn_Deg = [    # ℃表示パターン
            '-**------',
            '*--*--***',
            '-**--****',
            '----**---',
            '----**---',
            '----**---',
            '-----****',
            '------***'
        ]
        
        self.ptn_tmp0 = [   # 中心気温(25)表示パターン(背景と混ざ習い様に上下右1ドット空けている)
            '--------',
            '***-***-',
            '--*-*---',
            '***-***-',
            '*-----*-',
            '***-***-',
            '--------'
        ]
        
        self.ptn_prs0 = [   # 中心気圧(1015)表示パターン(背景と混ざ習い様に上下右1ドット空けている)
            '------------',
            '*--*--*-***-',
            '*-*-*-*-*---',
            '*-*-*-*-***-',
            '*-*-*-*---*-',
            '*--*--*-***-',
            '------------'
        ]

        self.ptn_moon_new = [   # 新月
            '------****------',
            '----**----**----',
            '---*--------*---',
            '--*----------*--',
            '-*------------*-',
            '-*------------*-',
            '*--------------*',
            '*--------------*',
            '-*------------*-',
            '-*------------*-',
            '--*----------*--',
            '---*--------*---',
            '----**----**----',
            '------****------'
        ]
        self.ptn_moon_crescent = [   # 三日月
            '------****------',
            '----**----**----',
            '---*------***---',
            '--*--------***--',
            '-*----------***-',
            '-*----------***-',
            '*-----------****',
            '*-----------****',
            '-*----------***-',
            '-*----------***-',
            '--*--------***--',
            '---*------***---',
            '----**----**----',
            '------****------'
        ]
        self.ptn_moon_first_quarter = [   # 上弦の月
            '------****------',
            '----**--****----',
            '---*----*****---',
            '--*-----******--',
            '-*------*******-',
            '-*------*******-',
            '*-------********',
            '*-------********',
            '-*------*******-',
            '-*------*******-',
            '--*-----******--',
            '---*----*****---',
            '----**--****----',
            '------****------'
        ]
        self.ptn_moon_full = [   # 満月
            '------****------',
            '----********----',
            '---**********---',
            '--************--',
            '-**************-',
            '-**************-',
            '****************',
            '****************',
            '-**************-',
            '-**************-',
            '--************--',
            '---**********---',
            '----********----',
            '------****------'
        ]
        self.ptn_moon_last_quarter = [   # 下弦の月
            '------****------',
            '----****--**----',
            '---*****----*---',
            '--******-----*--',
            '-*******------*-',
            '-*******------*-',
            '********-------*',
            '********-------*',
            '-*******------*-',
            '-*******------*-',
            '--******-----*--',
            '---*****----*---',
            '----****--**----',
            '------****------'
        ]
        self.ptn_moon_remaining = [   # 残月
            '------****------',
            '----**----**----',
            '---***------*---',
            '--***--------*--',
            '-***----------*-',
            '-***----------*-',
            '****-----------*',
            '****-----------*',
            '-***----------*-',
            '-***----------*-',
            '--***--------*--',
            '---***------*---',
            '----**----**----',
            '------****------'
        ]
        
            
        # リアルタイムクロック
        self.gRtc = RTC()
        
        # LED Pin定義
        self.pin_led1 = Pin(DO_LED1, Pin.OUT)
        self.pin_led2 = Pin(DO_LED2, Pin.OUT)
        
        # I2C定義
        self.i2c_sda = Pin(DO_I2C_SDA, Pin.OUT, Pin.PULL_UP)
        self.i2c_scl = Pin(DO_I2C_SCL, Pin.OUT, Pin.PULL_UP)
        self.i2c = SoftI2C(scl=self.i2c_scl, sda=self.i2c_sda, freq=100000) # freq=400000
        self.i2cScan = self.i2c.scan() # アドレス取得
        
        # bmp280初期化
        self.gBmp = BMP280(self.i2c, addr=0x76)
        
        # SSD1306ディスプレイの初期化(画面128x64)
        self.gOled = SSD1306_I2C(OLED_W, OLED_H, self.i2c, addr=0x3C)

        self.MOON_PERIOD = 29.530588 # 月の平均朔望周期（日）
        # 時計の針を描画するための専用バッファ
        # OLEDの画面サイズからバッファサイズを算出
        w = self.gOled.width
        h = self.gOled.height

        self.hand_buffer = bytearray(w * ((h + 7) // 8))

        self.hand_fb = framebuf.FrameBuffer(
            self.hand_buffer,
            w,
            h,
            framebuf.MONO_VLSB
        )

        if DBG_GRP == 1:
            HIST_TIME = 1


    # NTP時刻合わせ
    def ntp_adj(self):
        # Wi-Fiに接続
        
        wifi = network.WLAN(network.STA_IF)
        wifi.active(True)
        wifi.connect(WIFI_SSID, WIFI_PASS)
        
        timeout = WIFI_WAIT  # 最大30秒待機
        while not wifi.isconnected() and timeout > 0:
            self.dsp_msg(f"Connecting {timeout}", 1)
            time.sleep(1)
            timeout -= 1
        
        if not wifi.isconnected():
            self.dsp_msg("Wi-Fi Error!", 1)
            return  # 関数を終了
        
        print("Wi-Fi接続成功:", wifi.ifconfig())
        self.dsp_msg("Connected.", 1)
        
        # NTPサーバーを変更
        ntptime.host = "ntp.nict.jp"
        
        # NTPサーバーから時刻を取得してRTCに設定
        for attempt in range(WIFI_RETRY):  # 最大5回リトライ
            try:
                ntptime.settime()
                self.dsp_msg("ntp-OK", 1)
                break
            except OSError as e:
               self.dsp_msg(f"ntp try {attempt + 1}/5", 1)
               time.sleep(2)  # 2秒待機
        else:
            self.dsp_msg(f"ntp ERROR!", 1)
        
        wifi.active(False)  # Wi-Fiを無効化してメモリを節約
        print("Wi-Fi無効化")
        
        # 現在時刻を取得
        current_time = self.gRtc.datetime()
        print("現在時刻:", current_time)
        
        # 日本時間に変換 (UTC+9)
        current_time = self.chg_JST(current_time)
        print("日本時間:", current_time)
        
        # 日本時間をRTCに設定
        self.gRtc.datetime(current_time)
        print("RTC設定:", current_time)
    
    # 日本時間に変換 (UTC+9)
    def chg_JST(self, current_time):
        # 日本時間に変換 (UTC+9)
        year, month, day, weekday, hour, minute, second, subseconds = current_time
        hour += 9
        if hour >= 24:
            hour -= 24
            # 日付を繰り上げ
            day += 1
            # 月末処理を考慮（簡易的な例）
            if month in [1, 3, 5, 7, 8, 10, 12] and day > 31:
                day = 1
                month += 1
            elif month in [4, 6, 9, 11] and day > 30:
                day = 1
                month += 1
            elif month == 2:
                # 閏年判定 (簡易)
                if (year % 4 == 0 and year % 100 != 0) or (year % 400 == 0):
                    if day > 29:
                        day = 1
                        month += 1
                else:
                    if day > 28:
                        day = 1
                        month += 1
            # 年末処理
            if month > 12:
                month = 1
                year += 1
        return((year, month, day, weekday, hour, minute, second, subseconds))
    
    # リアルタイムクロック設定
    def set_rtc(self):
        # リアルタイムクロック読み出し
        jst_time = self.gRtc.datetime()
        formatted_time = "{:04}{:02}{:02} {:02}{:02}{:02}".format(
            jst_time[0], jst_time[1], jst_time[2], jst_time[4], jst_time[5], jst_time[6]
        )
        print("RTC:", formatted_time)
        self.dsp_msg(formatted_time)
        
        # NTPで時刻同期
        self.ntp_adj()
        time.sleep(1)  # 1秒待機

    # テキスト拡大描画
    # scale: 拡大倍率(1以上の整数)
    def draw_text_scaled(self, text, x, y, scale):
        for i, char in enumerate(text):
            char_x = x + i * 8 * scale  # 各文字の描画開始位置
    
            # 文字を一度標準フォントで描画（オフスクリーン）
            temp_buf = bytearray(8 * 8)  # 一文字8x8ピクセル分のバッファ
            fb = framebuf.FrameBuffer(temp_buf, 8, 8, framebuf.MONO_VLSB)
            fb.text(char, 0, 0)
    
            # バッファ内のピクセルをOLEDに拡大描画
            for dx in range(8):
                for dy in range(8):
                    if fb.pixel(dx, dy):  # バッファ内のピクセルを確認
                        for sx in range(scale):
                            for sy in range(scale):
                                self.gOled.pixel(char_x + dx * scale + sx, y + dy * scale + sy, 1)
    
    # LED表示サブ
    def set_led(self, flash):
        if flash < 0:
            self.pin_led1.off()
            self.pin_led2.off()
        else:
            # 現在時刻を取得
            now = self.gRtc.datetime()
            now_min = now[5]
            if (now_min >= 0 and now_min <25) or (now_min >= 30 and now_min < 55):
                # 稼働中 0-24分 or 30-54分
                self.pin_led1.on()
                self.pin_led2.off()
            else:
                # 休憩中　25-29分 or 55-59分
                if flash == 0:
                    # 点灯
                    self.pin_led1.off()
                    self.pin_led2.on()
                else:
                    # 消灯
                    self.pin_led1.off()
                    self.pin_led2.off()
    
    # 初期画面表示
    def dsp_first(self, msg):
        osinfo = os.uname()
        self.dsp_msg("**MicroPython**", 1)
        self.dsp_msg(osinfo.sysname+ " "+ osinfo.release, 1)  # システム名+リリース番号 esp32 1.24.0
        self.dsp_msg("BMP280+SSD1315", 1)
        self.dsp_msg("I2C"+msg, 1)  # I2Cのアドレススキャン結果 [60, 118]
    
    # スクロール＆メッセージ表示
    def dsp_msg(self, msg, prt=0):
        self.gOled.scroll(0,-10)
        self.gOled.fill_rect(0, 50, self.gOled.width, 10, 0)  # 0で黒く塗りつぶしてクリア
        self.gOled.text(msg, 0, 50)
        self.gOled.show()
        if prt == 1:
            print(msg)
    
    # BMP280初期設定
    def init_bmp280(self):
        self.gBmp.reset()
        self.gBmp.use_case(BMP280_CASE_WEATHER) # 気象モードを使用
        self.gBmp.oversample(BMP280_OS_HIGH)    # オーバーサンプリング設定
        self.gBmp.temp_os = BMP280_TEMP_OS_8    # 温度のオーバーサンプリング
        self.gBmp.press_os = BMP280_PRES_OS_4   # 気圧のオーバーサンプリング
        self.gBmp.standby = BMP280_STANDBY_250  # センサーが低消費電力モードで動作する際のサンプル間の待機時間(250ms)
        self.gBmp.iir = BMP280_IIR_FILTER_2     # IIR（Infinite Impulse Response）フィルター設定。読み取ったデータに対してフィルタリングを行い、ノイズを軽減(フィルター係数2)
        self.gBmp.power_mode = BMP280_POWER_FORCED  #bmp.force_measure()
        #self.gBmp.power_mode = BMP280_POWER_NORMAL  #bmp.normal_measure() # 通常動作モード
        #self.gBmp.power_mode = BMP280_POWER_SLEEP  #bmp.sleep()
        #self.gBmp.spi3w = BMP280_SPI3W_ON       # SPI通信の3線モードを有効にします。I2C通信を使っている場合は不要 です。この設定は SPI通信 を使うときのみ関連します。
    
    # Pixcel反転
    def toggle_pixel(self, x, y):
        # ピクセルの座標が範囲内か確認
        if 0 <= x < self.gOled.width and 0 <= y < self.gOled.height:
            # ピクセルを管理する内部バッファにアクセス
            index = x + (y // 8) * self.gOled.width
            bit = 1 << (y % 8)
            # 現在のピクセル状態を取得して反転
            if self.gOled.buffer[index] & bit:
                self.gOled.buffer[index] &= ~bit  # ピクセルが1なら0にする
            else:
                self.gOled.buffer[index] |= bit  # ピクセルが0なら1にする
            
    # 全画面反転
    def toggle_disp(self):
        # 内部バッファの全ビットを反転
        for i in range(len(self.gOled.buffer)):
            self.gOled.buffer[i] ^= 0xFF
            
    # 気温グラフ表示(中心Y=36±12 25℃±2.4℃)(気温グラフを先に描く事)
    def draw_tmp_chart(self, hist):
        for i in range(len(hist)):
            if hist[i] == 0:
                continue

            y = int(GRP0 - (hist[i] - GRP_Y0_TMP) * GRP_A_TMP) # 25℃がy=GRP0, 0.2℃/pix(x/0.2 = x*5)
            if y < GRPYMIN:
                y = GRPYMIN
            if y > GRPYMAX:
                y = GRPYMAX

            self.gOled.vline(i, y, GRPYMAX-y, 1)
    
    # 気圧グラフ表示(中心Y=36±12 1015±12hPa)
    def draw_prs_chart(self, hist):
        for i in range(len(hist)):
            if hist[i] == 0:
                continue
            
            y = int(GRP0 - (hist[i] - GRP_Y0_PRS) * GRP_A_PRS) # 1015hPaがy=GRP0, 1hPa/pix
            if y < GRPYMIN:
                y = GRPYMIN
            if y > GRPYMAX:
                y = GRPYMAX
            
            self.toggle_pixel(i, y)
    
    # グラフベースライン描画
    def draw_base_line(self, x0, x1, y):
        for i in range(x0, x1+1, 2):     # 点線なので2ピクセル間隔
            self.gOled.pixel(i, y, 1)
            self.gOled.pixel(i+1, y, 0)
    
    # パターン描画
    def draw_pattern(self, x0, y0, ptn):
        for y, s in enumerate(ptn):
            for x in range(len(s)):
                if s[x] == "*":
                    self.gOled.pixel(x0+x, y0+y, 1)
                else:
                    self.gOled.pixel(x0+x, y0+y, 0)

            y += 1
    
    # パターン描画XOR
    def draw_pattern_xor(self, x0, y0, ptn):
        for y, s in enumerate(ptn):
            for x in range(len(s)):
                if s[x] == "*":
                    self.toggle_pixel(x0+x, y0+y)

            y += 1
    
    # 計測
    def measure(self):
        # BMP280計測
        self.gBmp.force_measure()  # 計測開始
        time.sleep(0.05)
        
        # 測定が完了していなかったら結果表示しない(sleep(0.05)で計測中にならない)
        fmes = True
        fupd = True
        flgdsp = 0
        while True:
            fmes = self.gBmp.is_measuring  # True:計測中
            fupd = self.gBmp.is_updating   # True:更新中
            if (fmes or fupd) == False:
                break
            
            flg = fmes * 10 + fupd
            if flgdsp != flg:
                flgdsp = flg
                self.gOled.fill_rect(68, 56, 8, 16, 0)  # 0で黒く塗りつぶしてクリア
                if fmes == True:
                    self.gOled.text("M", 112, 48) # 計測中

                if fupd == True:
                    self.gOled.text("U", 120, 48) # 更新中
                
                self.gOled.show()

            time.sleep(0.05)
        
        if flgdsp != 0:
            self.gOled.fill_rect(68, 56, 8, 16, 0)  # 0で黒く塗りつぶしてクリア
            self.gOled.show()

        # 測定値取得
        self.temp = self.gBmp.temperature     # Tempture(C)
        self.pres = self.gBmp.pressure / 100  # Pressure(Pa)/100 = hPa
        
        # デバッグ用数値セット
        if DBG_GRP == 1:
            self.temp = GRP_Y0_TMP + math.sin(math.radians(self.dbg_deg))*GRPY/GRP_A_TMP
            self.pres = GRP_Y0_PRS + math.cos(math.radians(self.dbg_deg))*GRPY/GRP_A_PRS
            
        # 測定値の履歴は平均を入れるので集計
        self.sum_cnt += 1
        self.sum_tmp += self.temp
        self.sum_prs += self.pres
            
    # OLEDディスプレイに表示
    #                111|1
    # X|0012344567889012|2
    # X|0864208642086420|8
    #Y +----------------+
    #00|12/31(SUN)      |00
    #08| @@ HHHH::MMMMSS|08
    #16| @@ HHH::::MMM  |16
    #24|~~~~~~~~~~~~~~~~|24 ←
    #32|----------------|32 ←グラフエリア
    #40|________________|40 ←
    #48|2244..00 C    MU|48
    #56|2244..00  1015Pa|56
    #64+----------------+64
    def display(self):
        self.gOled.fill(0)  # 画面クリア
        # 位置確認用
        if DBG_DSP == 1:
            self.gOled.text("M", 112, 48) # 計測中
            self.gOled.text("U", 120, 48) # 更新中
        
        # グラフエリアの仕切り
        self.draw_base_line(GRPXMIN, GRPXMAX, GRPYMIN)
        self.draw_base_line(GRPXMIN, GRPXMAX, GRPYMAX)
        
        now = self.gRtc.datetime()

        # 月齢表示
        dsp_day = now[2]
        moon_age = 0
        if DBG_DSP == 1:
            dsp_day = int(now[6] / 2)+1
            moon_age = self.get_moon_phase(2025, 3, dsp_day)
        else:
            moon_age = self.get_moon_phase(now[0], now[1], now[2])
        
        self.draw_moon_shape(8, 9, moon_age)

        # 日付表示
        self.gOled.text(f"{now[1]:02}/{now[2]:02}({self.weekday[now[3]]})", 0, 0)  # 月/日(曜)

        # 時刻表示
        self.draw_text_scaled(":", 64, 8, scale=2)             # :
        self.draw_text_scaled(f"{now[4]:02}", 32, 8, scale=2)  # 時
        self.draw_text_scaled(f"{now[5]:02}", 80, 8, scale=2)  # 分
        self.gOled.text(f"{now[6]:02}", 112, 8)                # 秒
        
        # 気温表示
        self.draw_text_scaled(f"{self.temp:.1f}", 0, 48, scale=2)
        self.draw_pattern(66, 48, self.ptn_Deg) # ℃
        
        # 気温履歴
        self.draw_tmp_chart(self.h_tmp)
        
        # 気圧表示
        self.gOled.text(f"{self.pres:.0f}", 84, 56)
        self.draw_pattern(117, 56, self.ptn_hPa) # hPa
        
        # グラフ中央線
        self.draw_base_line(GRPXMIN, GRPXMAX, GRP0)
        
        # 気圧履歴
        self.draw_prs_chart(self.h_prs)

        # 中心気温表示
        self.draw_pattern(GRPXMIN, GRP0-7, self.ptn_tmp0)
        self.draw_pattern(GRPXMIN, GRP0  , self.ptn_prs0)
        
        self.gOled.show()


    # 月齢付きアナログ時計描画
    def draw_clock(self, moon_age):
        oled = self.gOled

        # 画面サイズ取得
        w = oled.width
        h = oled.height

        # 中心座標と最大半径
        cx = w // 2
        cy = h // 2
        r = (min(w, h) - 1) // 2

        # 現在時刻取得
        now = time.localtime()
        hour = now[3]
        minute = now[4]
        second = now[5]

        # 画面クリア
        oled.fill(0)

        # 月齢に応じた月を描画
        self.draw_moon(cx, cy, r, moon_age)

        # 針描画用バッファをクリア
        self.hand_fb.fill(0)

        # 文字盤の目盛り（12目盛り）
        for i in range(12):
            angle = i * math.pi / 6

            x1 = cx + round((r - 4) * math.sin(angle))
            y1 = cy - round((r - 4) * math.cos(angle))

            x2 = cx + round((r - 2) * math.sin(angle))
            y2 = cy - round((r - 2) * math.cos(angle))

            self.hand_fb.line(x1, y1, x2, y2, 1)

        # 時針の角度
        hour_angle = (
            hour % 12 + minute / 60 + second / 3600
        ) * 30

        # 分針の角度
        minute_angle = (minute + second / 60) * 6

        # 秒針の角度
        second_angle = second * 6

        # 針を専用バッファに描画
        self.draw_hand(cx, cy, hour_angle, int(r * 0.50), 3)
        self.draw_hand(cx, cy, minute_angle, int(r * 0.75), 2)
        self.draw_hand(cx, cy, second_angle, int(r * 0.90), 1)

        # 時計の中心点
        self.hand_fb.ellipse(cx, cy, 2, 2, 1, True)

        # 月の描画バッファと針のバッファをXOR合成
        for i in range(len(oled.buffer)):
            oled.buffer[i] ^= self.hand_buffer[i]

        # 画面更新
        oled.show()
    
    # 月齢に応じた月の描画
    def draw_moon(self, cx, cy, r, moon_age):
        oled = self.gOled

        # 月齢を0～1の位相に変換
        phase = (moon_age % self.MOON_PERIOD) / self.MOON_PERIOD

        # 月の明暗境界を計算する係数
        k = math.cos(2 * math.pi * phase)

        # 満ちていく月か、欠けていく月かを判定
        waxing = phase < 0.5

        # 円を水平線単位で描画
        for dy in range(-r, r + 1):

            # 円の中心から左右端までの距離
            dx = math.sqrt(r * r - dy * dy)

            if waxing:
                # 新月から満月：右側から明るくなる
                left = k * dx
                right = dx
            else:
                # 満月から新月：右側から暗くなる
                left = -dx
                right = -k * dx

            # 描画開始位置と終了位置
            x1 = cx + math.ceil(left)
            x2 = cx + math.floor(right)

            # 白い部分のみ描画
            if x2 >= x1:
                oled.hline(
                    x1,
                    cy + dy,
                    x2 - x1 + 1,
                    1
                )

        # 月の外周は常に白色で描画
        # 新月でも時計の外周が見えるようにする
        oled.ellipse(cx, cy, r, r, 1)    
    
    # 時計の針を専用バッファに描画
    def draw_hand(self, cx, cy, angle, length, thickness=1):

        # 12時方向を0度とする
        rad = angle * math.pi / 180

        sin_a = math.sin(rad)
        cos_a = math.cos(rad)

        # 針の先端座標
        x = cx + round(length * sin_a)
        y = cy - round(length * cos_a)

        # 針の太さに応じて平行線を描画
        for i in range(thickness):

            # 針の中心を基準にオフセット
            offset = i - thickness // 2

            # 針に対して垂直方向のオフセット
            dx = round(offset * cos_a)
            dy = round(offset * sin_a)

            self.hand_fb.line(
                cx + dx,
                cy + dy,
                x + dx,
                y + dy,
                1
            )    
    
    
    
    
    
    
    # 画面表示
    def disp(self, no):
        now = self.gRtc.datetime()
        if no == 0:
            # 月齢表示
            dsp_day = now[2]
            moon_age = 0
            if DBG_DSP == 1:
                dsp_day = int(now[6] / 2)+1
                moon_age = self.get_moon_phase(2025, 3, dsp_day)
            else:
                moon_age = self.get_moon_phase(now[0], now[1], now[2])
            self.draw_clock(moon_age)
            self.dsp_tm += 1
            if self.dsp_tm > 10:
                self.dsp_tm = 0
                self.dsp_no += 1
            
        elif no == 1:    # 日時表示
            # OLEDディスプレイに表示
            #                111|1
            # X|0012344567889012|2
            # X|0864208642086420|8
            #Y +----------------+
            #00|MMMM DDDD WWWWWW|00
            #08|MMMM/DDDD WWWWWW|08
            #16|                |16
            #24|            SSSS|24
            #32|            SSSS|32
            #40|HHHHHH  MMMMMM  |40
            #48|HHHHHH::MMMMMM  |48
            #56|HHHHHH::MMMMMM  |56
            #64+----------------+64
            self.gOled.fill(0)  # 画面クリア
            self.draw_text_scaled(f"{now[1]:02}", 0, 0, scale=2)  # 月
            self.draw_text_scaled("/", 32, 8, scale=1)             # /
            self.draw_text_scaled(f"{now[2]:02}", 40, 0, scale=2)  # 日
            s = f"{self.weekday[now[3]]}"
            self.draw_text_scaled(s, 80, 0, scale=2)  # 曜
            
            self.draw_text_scaled(f"{now[4]:02}", 0, 40, scale=3)   # 時
            self.draw_text_scaled(":", 48, 48, scale=2)             # :
            self.draw_text_scaled(f"{now[5]:02}", 64, 40, scale=3)  # 分
            self.draw_text_scaled(f"{now[6]:02}", 96, 24, scale=2)  # 秒
            self.dsp_tm += 1
            if self.dsp_tm > 10:
                self.dsp_tm = 0
                self.dsp_no += 1
            
        elif no == 2:    # 気圧温度表示
            # OLEDディスプレイに表示
            #                111|1
            # X|0012344567889012|2
            # X|0864208642086420|8
            #Y +----------------+
            #00|111222333444 hPa|00
            #08|111222333444    |08
            #16|              o |16
            #24|               C|24
            #32|22225555....9999|32
            #40|22225555....9999|40
            #48|22225555....9999|48
            #56|22225555....9999|56
            #64+----------------+64
            self.gOled.fill(0)  # 画面クリア
            # 気圧表示
            self.draw_text_scaled(f"{self.pres:.0f}", 0, 0, scale=3)
            self.gOled.text("hPa", 104, 0)
            # 気温表示
            self.draw_text_scaled(f"{self.temp:.1f}", 0, 32, scale=4)
            self.gOled.text("o", 112,18)
            self.gOled.text("C", 120,24)
            self.dsp_tm += 1
            if self.dsp_tm > 5:
                self.dsp_tm = 0
                self.dsp_no += 1

        self.gOled.show()

    # HIST_TIME(s)ごとに履歴に保存
    def history(self):   
        self.cnt_tim += 1
        if self.cnt_tim > HIST_TIME:
            self.cnt_tim = 0
            for i in range(OLED_W-1):
                self.h_tmp[i] = self.h_tmp[i+1]
                self.h_prs[i] = self.h_prs[i+1]
            
            self.h_tmp[OLED_W-1] = self.sum_tmp / self.sum_cnt
            self.h_prs[OLED_W-1] = self.sum_prs / self.sum_cnt
            #print("hist:", sum_cnt, sum_tmp, sum_prs)
            self.sum_cnt = 0
            self.sum_tmp = 0.0
            self.sum_prs = 0.0
            gc.collect()  # ガベージコレクションを実行
            #print("MEM used:", gc.mem_free())

    def get_moon_phase(self, year, month, day):
        # 基準日 (新月の日)
        base_year = 2000
        base_month = 1
        base_day = 6

        # 指定された日付
        target_year = year
        target_month = month
        target_day = day

        # 基準日から指定された日付までの日数を計算 (MicroPython対応)
        base_time = time.mktime((base_year, base_month, base_day, 0, 0, 0, 0, 0))
        target_time = time.mktime((target_year, target_month, target_day, 0, 0, 0, 0, 0))
        days_diff = (target_time - base_time) / (24 * 60 * 60)

        # 月の周期 (約29.5日)
        lunar_cycle = 29.53

        # 月齢を計算
        lunar_phase = (days_diff % lunar_cycle)
    
        #print(f"{year}/{month:2}/{day:2} 月齢{lunar_phase:.2f}")
        return lunar_phase

        # 満ち欠けを判定
    def draw_moon_shape(self, x, y, moon_age):
        """
        月齢に基づいて月の形を描画する
        :param moon_age: 月齢
        """
        if moon_age < 1.0:
            # 新月
            self.draw_pattern_xor(x, y, self.ptn_moon_new)
        elif 1.0 <= moon_age < 7.0:
            # 三日月
            self.draw_pattern_xor(x, y, self.ptn_moon_crescent)
        elif 7.0 <= moon_age < 14.0:
            # 上弦の月
            self.draw_pattern_xor(x, y, self.ptn_moon_first_quarter)
        elif 14.0 <= moon_age < 15.5:
            # 満月
            self.draw_pattern_xor(x, y, self.ptn_moon_full)
        elif 15.5 <= moon_age < 22.0:
            # 下弦の月
            self.draw_pattern_xor(x, y, self.ptn_moon_last_quarter)
        elif 22.0 <= moon_age < 29.53:
            # 残月
            self.draw_pattern_xor(x, y, self.ptn_moon_remaining)



    # メインループ
    def main_loop(self):
        while True:
            self.set_led(0) # LED 点灯
            time.sleep(0.5)

            self.measure() # 測定

            self.set_led(1) # LED 点滅
            self.disp(self.dsp_no)
            #self.history() # 履歴保存
            #self.display() # 表示
            time.sleep(0.4)
            
            if self.dsp_no >= MAX_DSP:
                self.dsp_no = 0
            
            # デバッグ用
            if DBG_GRP == 1:
                self.dbg_deg += 2
                if self.dbg_deg >= 360:
                    self.dbg_deg = 0

# メイン関数
def main():
    monitor = Monitor()
    monitor.set_led(-1)     # LED 消灯
    monitor.init_bmp280()   # BMP280初期設定
    monitor.dsp_first(str(monitor.i2cScan)) # 初期画面表示
    monitor.set_rtc()       # 時刻合わせ
    
    # メインループ
    monitor.main_loop()

# メイン実行
if __name__ == "__main__":
    main()
