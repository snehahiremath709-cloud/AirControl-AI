import cv2
import mediapipe as mp
import pyautogui
import tkinter as tk
from PIL import Image, ImageTk
import math
import time

# =====================================================
# AIRCONTROL AI - TOUCHLESS DESKTOP CONTROLLER
# =====================================================

# CAMERA SETTINGS
CAMERA_INDEX = 0
CAMERA_WIDTH = 640
CAMERA_HEIGHT = 480

# HAND TRACKING SETTINGS
MODEL_COMPLEXITY = 0
DETECTION_CONFIDENCE = 0.5
TRACKING_CONFIDENCE = 0.5

# CURSOR SETTINGS
CURSOR_SMOOTHING = 0.65
CURSOR_MARGIN = 0.08

# GESTURE SENSITIVITY
PINCH_THRESHOLD = 0.45

SCROLL_THRESHOLD = 0.004
SCROLL_MULTIPLIER = 1200
MAX_SCROLL_AMOUNT = 60

ZOOM_DISTANCE_THRESHOLD = 0.10

SWIPE_THRESHOLD = 0.13

# COOLDOWNS
CLICK_COOLDOWN = 0.4
ACTION_COOLDOWN = 1.0
ZOOM_COOLDOWN = 0.5
SWIPE_COOLDOWN = 0.8

pyautogui.FAILSAFE = True
pyautogui.PAUSE = 0.01

SCREEN_W, SCREEN_H = pyautogui.size()

# =====================================================
# MEDIAPIPE INITIALIZATION
# =====================================================

mp_hands = mp.solutions.hands
mp_draw = mp.solutions.drawing_utils

hands = mp_hands.Hands(
    static_image_mode=False,
    max_num_hands=2,
    model_complexity=MODEL_COMPLEXITY,
    min_detection_confidence=DETECTION_CONFIDENCE,
    min_tracking_confidence=TRACKING_CONFIDENCE
)

# =====================================================
# CAMERA INITIALIZATION
# =====================================================

cap = cv2.VideoCapture(CAMERA_INDEX, cv2.CAP_DSHOW)

if not cap.isOpened():
    cap = cv2.VideoCapture(CAMERA_INDEX)

if not cap.isOpened():
    hands.close()
    raise RuntimeError(
        "Camera could not be opened. Check camera permissions."
    )

cap.set(cv2.CAP_PROP_FRAME_WIDTH, CAMERA_WIDTH)
cap.set(cv2.CAP_PROP_FRAME_HEIGHT, CAMERA_HEIGHT)
cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)

# =====================================================
# GLOBAL VARIABLES
# =====================================================

cursor_x = SCREEN_W // 2
cursor_y = SCREEN_H // 2

paused = False
running = True

left_pinching = False
right_pinching = False

previous_scroll_y = None
previous_swipe_x = None

# ONE-HAND ZOOM TRACKING
zoom_reference = None

last_click = 0
last_action = 0
last_zoom = 0
last_swipe = 0

fps_start = time.time()
fps_frames = 0
fps = 0

# =====================================================
# HELPER FUNCTIONS
# =====================================================

def distance(p1, p2):
    return math.hypot(
        p1.x - p2.x,
        p1.y - p2.y
    )


def palm_width(lm):
    return max(distance(lm[5], lm[17]), 0.001)


def fingers_up(lm):
    return [
        lm[8].y < lm[6].y,
        lm[12].y < lm[10].y,
        lm[16].y < lm[14].y,
        lm[20].y < lm[18].y
    ]


def hand_center(lm):
    return (
        (lm[0].x + lm[9].x) / 2,
        (lm[0].y + lm[9].y) / 2
    )


def is_open_palm(lm):
    return all(fingers_up(lm))


def is_fist(lm):
    f = fingers_up(lm)

    thumb_folded = (
        distance(lm[4], lm[5]) < 0.5 * palm_width(lm)
    )

    return not any(f) and thumb_folded


def is_index_only(lm):
    f = fingers_up(lm)

    return (
        f[0]
        and not f[1]
        and not f[2]
        and not f[3]
    )


def is_two_fingers(lm):
    f = fingers_up(lm)

    return (
        f[0]
        and f[1]
        and not f[2]
        and not f[3]
    )


def is_thumbs_up(lm):
    f = fingers_up(lm)

    return (
        not any(f)
        and lm[4].y < lm[3].y - 0.04
        and distance(lm[4], lm[5]) > 0.5 * palm_width(lm)
    )


def is_thumbs_down(lm):
    f = fingers_up(lm)

    return (
        not any(f)
        and lm[4].y > lm[3].y + 0.04
        and distance(lm[4], lm[5]) > 0.5 * palm_width(lm)
    )


def zoom_action(direction):
    if direction > 0:
        pyautogui.hotkey("ctrl", "=")
    else:
        pyautogui.hotkey("ctrl", "-")


# =====================================================
# TKINTER CAMERA WINDOW
# =====================================================

root = tk.Tk()
root.title("AirControl AI - Live Hand Tracking")
root.geometry("500x410+20+20")
root.configure(bg="#101827")

root.attributes("-topmost", True)

title_label = tk.Label(
    root,
    text="AIRCONTROL AI | LIVE HAND TRACKING",
    font=("Arial", 11, "bold"),
    fg="white",
    bg="#101827"
)
title_label.pack(pady=5)

video_label = tk.Label(root, bg="black")
video_label.pack(padx=8, pady=5)

status_label = tk.Label(
    root,
    text="Starting camera...",
    font=("Arial", 10, "bold"),
    fg="#50e3a4",
    bg="#101827"
)
status_label.pack(pady=4)

fps_label = tk.Label(
    root,
    text="FPS: 0",
    fg="white",
    bg="#101827"
)
fps_label.pack()

# =====================================================
# CAMERA SHUTDOWN
# =====================================================

def close_program():
    global running

    if not running:
        return

    running = False

    cap.release()
    hands.close()

    root.destroy()
    print("AirControl AI stopped.")


root.protocol("WM_DELETE_WINDOW", close_program)

# =====================================================
# ONE-HAND GESTURES
# =====================================================

def process_one_hand(lm, now):

    global cursor_x, cursor_y
    global previous_scroll_y, previous_swipe_x
    global left_pinching, right_pinching
    global zoom_reference
    global last_click, last_swipe, last_zoom

    palm = palm_width(lm)

    # -------------------------------------------------
    # SCROLL: VICTORY GESTURE
    # -------------------------------------------------

    if is_two_fingers(lm):

        current_y = hand_center(lm)[1]

        if previous_scroll_y is not None:

            movement = previous_scroll_y - current_y

            if abs(movement) > SCROLL_THRESHOLD:

                amount = int(
                    max(
                        3,
                        min(
                            MAX_SCROLL_AMOUNT,
                            abs(movement) * SCROLL_MULTIPLIER
                        )
                    )
                )

                pyautogui.scroll(
                    amount if movement > 0 else -amount
                )

        previous_scroll_y = current_y

        left_pinching = False
        right_pinching = False
        previous_swipe_x = None
        zoom_reference = None

        return "SCROLL UP / DOWN"

    previous_scroll_y = None

    # -------------------------------------------------
    # LEFT AND RIGHT PINCH
    # -------------------------------------------------

    left_pinch = (
        distance(lm[4], lm[8]) < PINCH_THRESHOLD * palm
    )

    right_pinch = (
        distance(lm[4], lm[12]) < PINCH_THRESHOLD * palm
    )

    # LEFT CLICK: THUMB + INDEX

    if (
        left_pinch
        and not left_pinching
        and now - last_click > CLICK_COOLDOWN
    ):

        pyautogui.click()
        last_click = now

    # RIGHT CLICK: THUMB + MIDDLE

    elif (
        right_pinch
        and not right_pinching
        and now - last_click > CLICK_COOLDOWN
    ):

        pyautogui.rightClick()
        last_click = now

    left_pinching = left_pinch
    right_pinching = right_pinch

    if left_pinch or right_pinch:

        previous_swipe_x = None
        zoom_reference = None

        return "PINCH CLICK"

    # -------------------------------------------------
    # ZOOM: THUMB + INDEX DISTANCE
    # -------------------------------------------------
    # Fingers move apart = ZOOM IN
    # Fingers move closer = ZOOM OUT
    # Do not actually pinch the fingers.
    # -------------------------------------------------

    if is_index_only(lm):

        current_distance = distance(lm[4], lm[8])

        # Normalize distance using palm width
        normalized_distance = current_distance / palm

        if zoom_reference is None:

            zoom_reference = normalized_distance

        difference = normalized_distance - zoom_reference

        if (
            abs(difference) > ZOOM_DISTANCE_THRESHOLD
            and now - last_zoom > ZOOM_COOLDOWN
        ):

            if difference > 0:

                zoom_action(1)
                status = "ZOOM IN"

            else:

                zoom_action(-1)
                status = "ZOOM OUT"

            last_zoom = now

            # Update reference after each zoom action
            zoom_reference = normalized_distance

            previous_swipe_x = None

            return status

    else:

        zoom_reference = None

    # -------------------------------------------------
    # CURSOR MOVEMENT
    # -------------------------------------------------

    if is_index_only(lm):

        x = lm[8].x
        y = lm[8].y

        x = (
            (x - CURSOR_MARGIN)
            / (1 - 2 * CURSOR_MARGIN)
        )

        y = (
            (y - CURSOR_MARGIN)
            / (1 - 2 * CURSOR_MARGIN)
        )

        x = max(0, min(1, x))
        y = max(0, min(1, y))

        target_x = int(x * SCREEN_W)
        target_y = int(y * SCREEN_H)

        cursor_x += int(
            (target_x - cursor_x) * CURSOR_SMOOTHING
        )

        cursor_y += int(
            (target_y - cursor_y) * CURSOR_SMOOTHING
        )

        pyautogui.moveTo(
            cursor_x,
            cursor_y,
            _pause=False
        )

        previous_swipe_x = None

        return "CURSOR CONTROL"

    # -------------------------------------------------
    # PRESENTATION SWIPE
    # -------------------------------------------------

    if is_open_palm(lm):

        current_x = hand_center(lm)[0]

        if previous_swipe_x is not None:

            movement = current_x - previous_swipe_x

            if now - last_swipe > SWIPE_COOLDOWN:

                if movement > SWIPE_THRESHOLD:

                    pyautogui.press("right")
                    last_swipe = now
                    previous_swipe_x = None

                    return "NEXT SLIDE"

                elif movement < -SWIPE_THRESHOLD:

                    pyautogui.press("left")
                    last_swipe = now
                    previous_swipe_x = None

                    return "PREVIOUS SLIDE"

        previous_swipe_x = current_x

        return "OPEN PALM - SWIPE"

    previous_swipe_x = None

    # -------------------------------------------------
    # UNDO
    # -------------------------------------------------

    if is_thumbs_up(lm):

        if now - last_click > ACTION_COOLDOWN:

            pyautogui.hotkey("ctrl", "z")
            last_click = now

        return "UNDO"

    # -------------------------------------------------
    # REDO
    # -------------------------------------------------

    if is_thumbs_down(lm):

        if now - last_click > ACTION_COOLDOWN:

            pyautogui.hotkey("ctrl", "y")
            last_click = now

        return "REDO"

    return "HAND DETECTED"


# =====================================================
# TWO-HAND GESTURES
# =====================================================

def process_two_hands(first, second, now):

    global last_action
    global zoom_reference

    # TWO FISTS: OPEN FILE EXPLORER

    if is_fist(first) and is_fist(second):

        zoom_reference = None

        if now - last_action > ACTION_COOLDOWN:

            pyautogui.hotkey("win", "e")
            last_action = now

        return "OPEN FILE EXPLORER"

    # TWO OPEN PALMS: SNAP WINDOW LEFT

    if is_open_palm(first) and is_open_palm(second):

        zoom_reference = None

        if now - last_action > ACTION_COOLDOWN:

            pyautogui.hotkey("win", "left")
            last_action = now

        return "SNAP WINDOW LEFT"

    # TWO-HAND ZOOM REMOVED
    # ZOOM IS NOW CONTROLLED BY ONE HAND.

    zoom_reference = None

    return "TWO HANDS DETECTED"


# =====================================================
# CONTINUOUS CAMERA UPDATE
# =====================================================

def update_camera():

    global paused, zoom_reference
    global previous_scroll_y, previous_swipe_x
    global left_pinching, right_pinching
    global fps, fps_frames, fps_start

    if not running:
        return

    try:

        success, frame = cap.read()

        if not success:

            status_label.config(
                text="CAMERA FRAME UNAVAILABLE",
                fg="red"
            )

            root.after(100, update_camera)
            return

        frame = cv2.flip(frame, 1)

        # MEDIAPIPE HAND DETECTION

        rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
        rgb.flags.writeable = False

        results = hands.process(rgb)

        rgb.flags.writeable = True

        now = time.time()
        status = "SHOW YOUR HAND"

        if results.multi_hand_landmarks:

            hand_list = results.multi_hand_landmarks

            # DRAW HAND LANDMARKS

            for hand in hand_list:

                mp_draw.draw_landmarks(
                    frame,
                    hand,
                    mp_hands.HAND_CONNECTIONS
                )

            # TWO HANDS

            if len(hand_list) >= 2 and not paused:

                first = hand_list[0].landmark
                second = hand_list[1].landmark

                status = process_two_hands(
                    first,
                    second,
                    now
                )

                previous_scroll_y = None
                previous_swipe_x = None

                left_pinching = False
                right_pinching = False

                zoom_reference = None

            # ONE HAND

            else:

                if len(hand_list) == 1:

                    zoom_reference = (
                        zoom_reference
                        if zoom_reference is not None
                        else None
                    )

                    lm = hand_list[0].landmark

                    if paused:

                        if is_open_palm(lm):

                            paused = False
                            status = "RESUMED"

                        else:

                            status = (
                                "PAUSED - OPEN PALM TO RESUME"
                            )

                    elif is_fist(lm):

                        paused = True

                        status = (
                            "PAUSED - OPEN PALM TO RESUME"
                        )

                        previous_scroll_y = None
                        previous_swipe_x = None
                        zoom_reference = None

                        left_pinching = False
                        right_pinching = False

                    else:

                        status = process_one_hand(lm, now)

        else:

            zoom_reference = None

            previous_scroll_y = None
            previous_swipe_x = None

            left_pinching = False
            right_pinching = False

        # -------------------------------------------------
        # STATUS ON CAMERA
        # -------------------------------------------------

        color = (
            (0, 0, 255)
            if paused
            else (50, 220, 80)
        )

        cv2.rectangle(
            frame,
            (5, 5),
            (430, 45),
            (20, 20, 20),
            -1
        )

        cv2.putText(
            frame,
            status,
            (15, 32),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.55,
            color,
            2
        )

        # -------------------------------------------------
        # FPS
        # -------------------------------------------------

        fps_frames += 1

        if now - fps_start >= 1:

            fps = fps_frames / (now - fps_start)

            fps_frames = 0
            fps_start = now

        cv2.putText(
            frame,
            f"FPS: {fps:.1f}",
            (frame.shape[1] - 130, 30),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.65,
            (255, 255, 255),
            2
        )

        # -------------------------------------------------
        # TKINTER CAMERA PREVIEW
        # -------------------------------------------------

        rgb_frame = cv2.cvtColor(
            frame,
            cv2.COLOR_BGR2RGB
        )

        image = Image.fromarray(rgb_frame)
        image = image.resize((460, 280))

        photo = ImageTk.PhotoImage(image=image)

        video_label.configure(image=photo)
        video_label.image = photo

        status_label.config(
            text=status,
            fg="#ff5555" if paused else "#50e3a4"
        )

        fps_label.config(
            text=f"FPS: {fps:.1f}"
        )

    except Exception as error:

        print("Camera update error:", error)

        status_label.config(
            text="ERROR - CHECK TERMINAL",
            fg="red"
        )

    # KEEP CAMERA RUNNING

    root.after(15, update_camera)


# =====================================================
# START PROGRAM
# =====================================================

root.after(100, update_camera)

# DO NOT REMOVE THIS LINE
root.mainloop()