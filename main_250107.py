# 時計、気圧、温度モニタ
#
# bmp280.py、ssd1306.pyをデバイスのルート(/)に転送する事 SSD1315でも使える
# 241218 NTPサーバから時刻を取得し、時計表示を追加
# 241219 gRtc, gOled, gBmpをグローバル変数にした。時刻合わせをやめている
# 241220 時刻合わせをすると、じばらくしてハングするので、
#        RTCが2000年だったら時刻合わせして、soft_resetするようにしてみた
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
DBG_GRP = 0     # グラフ表示ダミー
DBG_DSP = 0     # LCDダミー表示

# 定数
OLED_W = 128    # OLED幅
OLED_H = 64     # OLED高さ
HIST_TIME = 300 # 履歴保存周期(s)
GRP0 = 32       # グラフ0位置
GRPY = 16       # グラフY幅
GRPXMIN = 0     # グラフX座標最小
GRPXMAX = 127   # グラフX座標最大
GRPYMIN = GRP0 - GRPY     # グラフY座標最小
GRPYMAX = GRP0 + GRPY - 2 # グラフY座標最大(文字と重ならないように-2)
GRP_Y0_TMP = 25   # グラフ中心気温
GRP_Y0_PRS = 1015 # グラフ中心気圧
GRP_A_TMP = 5     # グラフ傾き気温
GRP_A_PRS = 1     # グラフ傾き気圧

ptn_hPa = [
    '*---**-----',
    '*---*-*--*-',
    '***-**---**',
    '*-*-*---*-*',
    '*-*-*----**'
]

ptn_Deg = [
    '-*-----',
    '*-*--**',
    '-*--*--',
    '----*--',
    '-----**'
]

ptn_tmp0 = [
    '--------',
    '***-***-',
    '--*-*---',
    '***-***-',
    '*-----*-',
    '***-***-',
    '--------'
]

ptn_prs0 = [
    '------------',
    '*--*--*-***-',
    '*-*-*-*-*---',
    '*-*-*-*-***-',
    '*-*-*-*---*-',
    '*--*--*-***-',
    '------------'
]

if (DBG_GRP == 1):
    HIST_TIME = 1

# NTP時刻合わせ
def ntp_adj():
    # Wi-Fiに接続
    ssid = "decoXE75_Guest"
    password = "NextGuest0"

    wifi = network.WLAN(network.STA_IF)
    wifi.active(True)
    wifi.connect(ssid, password)
    
    print("接続中...")
    timeout = 30  # 最大30秒待機
    while not wifi.isconnected() and timeout > 0:
        dsp_msg(f"Connecting {timeout}")
        time.sleep(1)
        timeout -= 1

    if not wifi.isconnected():
        print("Wi-Fi接続失敗")
        dsp_msg("Wi-Fi Error!")
        return  # 関数を終了
    
    print("Wi-Fi接続成功:", wifi.ifconfig())
    dsp_msg("Connected.")

    # NTPサーバーを変更
    ntptime.host = "ntp.nict.jp"

    # NTPサーバーから時刻を取得してRTCに設定
    for attempt in range(5):  # 最大5回リトライ
        try:
            ntptime.settime()
            dsp_msg("ntp-OK")
            break
        except OSError as e:
           dsp_msg(f"ntp try {attempt + 1}/5")
           print(f"NTP接続失敗 ({attempt + 1}/5):", e)
           time.sleep(2)  # 2秒待機
    else:
        print("NTPサーバーに接続できませんでした")    
        dsp_msg(f"ntp ERROR!")
    
    wifi.active(False)  # Wi-Fiを無効化してメモリを節約
    print("Wi-Fi無効化")
    
    # 現在時刻を取得
    current_time = gRtc.datetime()
    print("現在時刻:", current_time)

    # 日本時間に変換 (UTC+9)
    current_time = chg_JST(current_time)
    print("日本時間:", current_time)

    # 日本時間をRTCに設定
    gRtc.datetime(current_time)
    print("RTC設定:", current_time)

# 日本時間に変換 (UTC+9)
def chg_JST(current_time):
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
def set_rtc():
    # リアルタイムクロック読み出し
    jst_time = gRtc.datetime()
    formatted_time = "{:04}{:02}{:02} {:02}{:02}{:02}".format(
        jst_time[0], jst_time[1], jst_time[2], jst_time[4], jst_time[5], jst_time[6]
    )
    print("RTC:", formatted_time)
    dsp_msg(formatted_time)
    
    # NTPで時刻同期
    ntp_adj()
    
    #machine.soft_reset() #ソフトリセット中止
    
    time.sleep(1)  # 1秒待機

# テキスト拡大描画
# scale: 拡大倍率(1以上の整数)
def draw_text_scaled(text, x, y, scale):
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
                            gOled.pixel(char_x + dx * scale + sx, y + dy * scale + sy, 1)

# LED交互表示サブ
def sw_led(no):
    if (no == 0):
        pin_led1.on()
        pin_led2.off()
    else:
        pin_led1.off()
        pin_led2.on()

# 初期画面表示
def dsp_first(msg):
    osinfo = os.uname()
    dsp_msg("**MicroPython**")
    dsp_msg(osinfo.sysname+ " "+ osinfo.release)  # システム名+リリース番号 esp32 1.24.0
    dsp_msg("BMP280+SSD1315")
    dsp_msg("I2C"+msg)   # I2Cのアドレススキャン結果 [60, 118]

# スクロール＆メッセージ表示
def dsp_msg(msg):
    gOled.scroll(0,-10)
    gOled.fill_rect(0, 50, gOled.width, 10, 0)  # 0で黒く塗りつぶしてクリア
    gOled.text(msg, 0, 50)
    gOled.show()

# BMP280初期設定
def init_bmp280():
    gBmp.reset()
    gBmp.use_case(BMP280_CASE_WEATHER) # 気象モードを使用
    gBmp.oversample(BMP280_OS_HIGH)    # オーバーサンプリング設定
    gBmp.temp_os = BMP280_TEMP_OS_8    # 温度のオーバーサンプリング
    gBmp.press_os = BMP280_PRES_OS_4   # 気圧のオーバーサンプリング
    gBmp.standby = BMP280_STANDBY_250  # センサーが低消費電力モードで動作する際のサンプル間の待機時間(250ms)
    gBmp.iir = BMP280_IIR_FILTER_2     # IIR（Infinite Impulse Response）フィルター設定。読み取ったデータに対してフィルタリングを行い、ノイズを軽減(フィルター係数2)
    gBmp.power_mode = BMP280_POWER_FORCED  #bmp.force_measure()
    #gBmp.power_mode = BMP280_POWER_NORMAL  #bmp.normal_measure() # 通常動作モード
    #gBmp.power_mode = BMP280_POWER_SLEEP  #bmp.sleep()
    #gBmp.spi3w = BMP280_SPI3W_ON       # SPI通信の3線モードを有効にします。I2C通信を使っている場合は不要 です。この設定は SPI通信 を使うときのみ関連します。

# Pixcel反転
def toggle_pixel(x, y):
    # ピクセルの座標が範囲内か確認
    if 0 <= x < gOled.width and 0 <= y < gOled.height:
        # ピクセルを管理する内部バッファにアクセス
        index = x + (y // 8) * gOled.width
        bit = 1 << (y % 8)
        # 現在のピクセル状態を取得して反転
        if gOled.buffer[index] & bit:
            gOled.buffer[index] &= ~bit  # ピクセルが1なら0にする
        else:
            gOled.buffer[index] |= bit  # ピクセルが0なら1にする
        
# 気温履歴表示(中心Y=32±16 25℃±3.2℃)(気温グラフを先に描く事)
def draw_tmp_chart(hist):
    for i in range(len(hist)):
        if (hist[i] == 0):
            continue
        y = int(GRP0 - (hist[i] - GRP_Y0_TMP) * GRP_A_TMP) # 25℃がy=32, 0.2℃/pix(x/0.2 = x*5)
        if (y < GRPYMIN):
            y = GRPYMIN
        if (y > GRPYMAX):
            y = GRPYMAX 
        gOled.vline(i, y, GRPYMAX-y, 1)

# 気圧履歴表示(中心Y=32±16 1015±16hPa)
def draw_prs_chart(hist):
    for i in range(len(hist)):
        if (hist[i] == 0):
            continue
        y = int(GRP0 - (hist[i] - GRP_Y0_PRS) * GRP_A_PRS) # 1015hPaがy=32, 1hPa/pix
        if (y < GRPYMIN):
            y = GRPYMIN
        if (y > GRPYMAX):
            y = GRPYMAX
        #gOled.pixel(i, y, 1)
        toggle_pixel(i, y)

# グラフベースライン描画
def draw_base_line(x0, x1, y):
    for i in range(x0, x1+1, 2):
        gOled.pixel(i, y, 1)
        gOled.pixel(i+1, y, 0)

# パターン描画
def draw_pattern(x0, y0, ptn):
    y = 0
    for s in ptn:
        for x in range(len(s)):
            if s[x] == "*":
                gOled.pixel(x0+x, y0+y, 1)
            else:
                gOled.pixel(x0+x, y0+y, 0)
        y += 1


#----------
# main
#----------

# リアルタイムクロック
gRtc = RTC()

# LED Pin定義
pin_led1 = Pin(23, Pin.OUT)
pin_led2 = Pin(33, Pin.OUT)

# I2C定義
i2c_sda = Pin(25, Pin.OUT, Pin.PULL_UP)
i2c_scl = Pin(26, Pin.OUT, Pin.PULL_UP)
i2c = SoftI2C(scl=i2c_scl, sda=i2c_sda, freq=100000) # freq=400000
i2cScan = i2c.scan() # アドレス取得

# bmp280初期化
gBmp = BMP280(i2c, addr=0x76)
init_bmp280()

# SSD1306ディスプレイの初期化(画面128x64)
gOled = SSD1306_I2C(OLED_W, OLED_H, i2c, addr=0x3C)
dsp_first(str(i2cScan))

# 時刻合わせ
set_rtc()

cnt_tim = 0
h_tmp = [0.0] * OLED_W # 気温履歴
h_prs = [0.0] * OLED_W # 気圧履歴
sum_cnt = 0
sum_tmp = 0.0
sum_prs = 0.0


dbg_deg = 0

# 永久ループ
while True:
    # LED 点滅
    sw_led(0)
    time.sleep(0.5)
    sw_led(1)
    time.sleep(0.4)
    
    # BMP280計測
    #gBmp.normal_measure()     # 通常動作モード(これやらないと計測しない)
    gBmp.force_measure()  # Trigger a new measurement in case of static values
    time.sleep(0.1)  # Allow time for the measurement to complete
    
    # 測定が完了していなかったら結果表示しない
    fmes = gBmp.is_measuring  # True while measuring
    fupd = gBmp.is_updating   # True while copying data to registers
    if (fmes == True):
        gOled.text("M", 68, 56) # 計測中
    if (fupd == True):
        gOled.text("U", 76, 56) # 更新中
    if (fmes or fupd == True):
        continue
    
    # OLED to char-pos
    #                111|1
    # X|0012344567889012|2
    # X|0864208642086420|8
    #Y +----------------+
    #00|C HHHH::MMMMSS  |00
    #08|T HHH::::MMM    |08
    #16|                |16
    #24|________________|24
    #32|                |32
    #40|                |40
    #48|2244..00 C   hPa|48
    #56|2244..00 MU 1015|56
    #64+----------------+64

    # 測定値取得
    temp = gBmp.temperature     # Tempture(C)
    pres = gBmp.pressure / 100  # Pressure(Pa)/100 = hPa
    
    # デバッグ用数値セット
    if (DBG_GRP == 1):
        temp = GRP_Y0_TMP + math.sin(math.radians(dbg_deg))*GRPY/GRP_A_TMP
        pres = GRP_Y0_PRS + math.cos(math.radians(dbg_deg))*GRPY/GRP_A_PRS
        #print(temp, pres)
    
    # 測定値の履歴は平均を入れるので集計
    sum_cnt += 1
    sum_tmp += temp
    sum_prs += pres
    
    # OLEDディスプレイに表示
    gOled.fill(0)  # 画面クリア
    # 位置確認用
    if (DBG_DSP == 1):
        gOled.text("M", 68, 56) # 計測中
        gOled.text("U", 76, 56) # 更新中
        gOled.text("C", 0, 0) # 接続中
        gOled.text("T", 0, 8) # 時刻合わせ中
    
    # グラフエリアの仕切り
    draw_base_line(GRPXMIN, GRPXMAX, GRPYMIN)
    draw_base_line(GRPXMIN, GRPXMAX, GRPYMAX)

    # 時刻表示
    now = gRtc.datetime()
    draw_text_scaled(":", 48, 0, scale=2)  # :
    draw_text_scaled(f"{now[4]:02}", 16, 0, scale=2)  # 時
    draw_text_scaled(f"{now[5]:02}", 64, 0, scale=2)  # 分
    gOled.text(f"{now[6]:02}", 96, 0)       # 秒
    
    # 気温表示
    draw_text_scaled(f"{temp:.1f}", 0, 48, scale=2)
    #gOled.text("C", 68, 48)
    draw_pattern(68, 48, ptn_Deg)
   
    # 気温履歴
    draw_tmp_chart(h_tmp)
    
    # 気圧表示
    gOled.text(f"{pres:.0f}", 96, 56)
    #gOled.text("hPa", 104, 56)
    draw_pattern(117, 48, ptn_hPa)

    # グラフ中央線
    draw_base_line(GRPXMIN, GRPXMAX, GRP0)
    
    # 気圧履歴
    draw_prs_chart(h_prs)

    # HIST_TIME(s)ごとに履歴に保存
    cnt_tim += 1
    if (cnt_tim > HIST_TIME):
        cnt_tim = 0
        for i in range(OLED_W-1):
            h_tmp[i] = h_tmp[i+1]
            h_prs[i] = h_prs[i+1]
        h_tmp[OLED_W-1] = sum_tmp / sum_cnt
        h_prs[OLED_W-1] = sum_prs / sum_cnt
        #print("hist:", sum_cnt, sum_tmp, sum_prs)
        sum_cnt = 0
        sum_tmp = 0.0
        sum_prs = 0.0
        gc.collect()  # ガベージコレクションを実行
        print("MEM used:", gc.mem_free())       

    draw_pattern(GRPXMIN, GRP0-6, ptn_tmp0)
    draw_pattern(GRPXMIN, GRP0, ptn_prs0)
    gOled.show()
    
    # デバッグ用
    if (DBG_GRP == 1):
       dbg_deg += 2
       if (dbg_deg >= 360):
           dbg_deg = 0
    
'''
import machine
from machine import Pin, SoftI2C, RTC
import time
import ntptime
import network
from bmp280 import BMP280
from ssd1306 import SSD1306_I2C
import framebuf
import gc

# 定数
OLED_W = 128    # OLED幅
OLED_H = 64     # OLED高さ
HIST_TIME = 600 # 履歴保存周期(s)
GRP0 = 32       # グラフ0位置
GRPY = 16       # グラフY幅
GRPXMIN = 0     # グラフX座標最小
GRPXMAX = 127   # グラフX座標最大
GRPYMIN = GRP0 - GRPY     # グラフY座標最小
GRPYMAX = GRP0 + GRPY - 2 # グラフY座標最大(文字と重ならないように-2)

class Monitor:
    def __init__(self):
        self.rtc = RTC()
        self.oled = SSD1306_I2C(OLED_W, OLED_H, SoftI2C(scl=Pin(22), sda=Pin(21)))
        self.bmp = BMP280(SoftI2C(scl=Pin(22), sda=Pin(21)))
        self.h_tmp = [0] * OLED_W
        self.h_prs = [0] * OLED_W
        self.sum_cnt = 0
        self.sum_tmp = 0.0
        self.sum_prs = 0.0
        self.cnt_tim = 0

    def sync_time(self):
        try:
            ntptime.settime()
        except Exception as e:
            print("NTP時刻合わせに失敗しました:", e)

    def display_time(self):
        # 時刻表示のコード
        pass

    def draw_tmp_chart(self):
        # 温度チャート描画のコード
        pass

    def update_history(self):
        self.cnt_tim += 1
        if self.cnt_tim > HIST_TIME:
            self.cnt_tim = 0
            for i in range(OLED_W - 1):
                self.h_tmp[i] = self.h_tmp[i + 1]
                self.h_prs[i] = self.h_prs[i + 1]
            self.h_tmp[OLED_W - 1] = self.sum_tmp / self.sum_cnt
            self.h_prs[OLED_W - 1] = self.sum_prs / self.sum_cnt
            self.sum_cnt = 0
            self.sum_tmp = 0.0
            self.sum_prs = 0.0
            gc.collect()
            print("MEM used:", gc.mem_free())

    def main_loop(self):
        while True:
            self.draw_tmp_chart()
            self.update_history()
            self.oled.show()
            time.sleep(1)

def main():
    monitor = Monitor()
    monitor.sync_time()
    monitor.main_loop()

if __name__ == "__main__":
    main()
'''