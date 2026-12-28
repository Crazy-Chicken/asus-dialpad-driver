from libevdev import EV_KEY, EV_REL

top_right_icon_width = 250
top_right_icon_height = 250

circle_diameter = 1096
center_button_diameter = 364
circle_center_x = 586
circle_center_y = 578


#
# below is just example configuration for some applications
#
app_shortcuts = {
    "/usr/share/code/code": {
        "center": [
            {"trigger": "release", "duration": 0.5}
        ],
        "Notifications": {
          "value": "dconf read /io/elementary/notifications/do-not-disturb",
          "icons": {
              "true": "/usr/share/icons/elementary/status/symbolic/notification-disabled-symbolic.svg",
              "false": "/usr/share/icons/elementary/status/symbolic/notification-symbolic.svg"
          },
          # toggles do-not-disturb
          "command": 'dconf write /io/elementary/notifications/do-not-disturb "$( [ "$(dconf read /io/elementary/notifications/do-not-disturb)" = "true" ] && echo false || echo true )"',
        },
        "Edit": {
            "icon": "/usr/share/icons/elementary/status/symbolic/media-playlist-repeat-symbolic-rtl.svg",
            "treshold": 180,
            "clockwise": [
                {
                    "key": [EV_KEY.KEY_LEFTCTRL, EV_KEY.KEY_Y],
                    "trigger": "immediate"
                }
            ],
            "counterclockwise": [
                {
                    "key": [EV_KEY.KEY_LEFTCTRL, EV_KEY.KEY_Z],
                    "trigger": "immediate"
                }
            ]
        },
        "Volume": {
            "icon": "/usr/share/icons/elementary/status/symbolic/audio-volume-medium-symbolic.svg",
            "value": "pactl get-sink-volume @DEFAULT_SINK@ | grep -oP '\\d+%' | head -n 1 | tr -d '%'",
            "unit": "%",
            "clockwise": [
              {"command": "pactl set-sink-volume @DEFAULT_SINK@ +8%", "trigger": "immediate"}
            ],
            "counterclockwise": [
              {"command": "pactl set-sink-volume @DEFAULT_SINK@ -8%", "trigger": "immediate"}
            ]
        },
        "Scroll": {
            "icon": "/usr/share/icons/elementary/status/symbolic/rotation-allowed-symbolic.svg",
            "clockwise": [
               {"key": [EV_REL.REL_WHEEL, EV_REL.REL_WHEEL_HI_RES], "value": [1, 120], "trigger": "immediate"},
            ],
            "counterclockwise": [
              {"key": [EV_REL.REL_WHEEL, EV_REL.REL_WHEEL_HI_RES], "value": [-1, -120], "trigger": "immediate"},
            ]
        },
        "Brightness": {
            "icon": "/usr/share/icons/elementary/status/symbolic/display-brightness-symbolic.svg",
            # requires to install `$ sudo apt install brightnessctl`
            #
            # $ brightnessctl -m
            #       intel_backlight,backlight,343,86%,400
            #
            "value": "brightnessctl -m | cut -d, -f4 | tr -d '%'",
            "unit": "%",
            "clockwise": [
              {"key": EV_KEY.KEY_BRIGHTNESSUP, "trigger": "immediate"},
            ],
            "counterclockwise": [
              {"key": EV_KEY.KEY_BRIGHTNESSDOWN, "trigger": "immediate"},
            ]
        }
    },
    "none": {
        "center": [
          {"key": EV_KEY.KEY_MUTE, "trigger": "release", "duration": 1, "modifier": EV_KEY.KEY_LEFTSHIFT}
        ],
        "Громкость": {
            "icon": "audio-volume-medium-symbolic",
            "value": "wpctl get-volume @DEFAULT_AUDIO_SINK@ | awk '{printf \"%d\", $2*100}'",
            "unit": "%",
            "clockwise":        [{"command": "wpctl set-volume -l 1.0 @DEFAULT_AUDIO_SINK@ 5%+", "trigger": "immediate"}],
            "counterclockwise": [{"command": "wpctl set-volume -l 1.0 @DEFAULT_AUDIO_SINK@ 5%-", "trigger": "immediate"}],
        },
        "Микрофон": {
            "icon": "audio-input-microphone-symbolic",
            "value": "wpctl get-volume @DEFAULT_AUDIO_SOURCE@ | awk '{printf \"%d\", $2*100}'",
            "unit": "%",
            "clockwise":        [{"command": "wpctl set-volume @DEFAULT_AUDIO_SOURCE@ 5%+", "trigger": "immediate"}],
            "counterclockwise": [{"command": "wpctl set-volume @DEFAULT_AUDIO_SOURCE@ 5%-", "trigger": "immediate"}],
        },
        "Яркость": {
            "icon": "display-brightness-symbolic",
            "value": "brightnessctl -m | cut -d, -f4 | tr -d '%'",
            "unit": "%",
            "clockwise":        [{"command": "brightnessctl set 5%+", "trigger": "immediate"}],
            "counterclockwise": [{"command": "brightnessctl set 5%-", "trigger": "immediate"}],
        },
        "Прокрутка": {
            "icon": "rotation-allowed-symbolic",
            "clockwise":        [{"key": [EV_REL.REL_WHEEL, EV_REL.REL_WHEEL_HI_RES], "value": [ 1,  120], "trigger": "immediate"}],
            "counterclockwise": [{"key": [EV_REL.REL_WHEEL, EV_REL.REL_WHEEL_HI_RES], "value": [-1, -120], "trigger": "immediate"}],
        },
        "Горизонтальная прокрутка": {
            "icon": "object-flip-horizontal-symbolic",
            "clockwise":        [{"key": [EV_REL.REL_HWHEEL, EV_REL.REL_HWHEEL_HI_RES], "value": [ 1,  120], "trigger": "immediate"}],
            "counterclockwise": [{"key": [EV_REL.REL_HWHEEL, EV_REL.REL_HWHEEL_HI_RES], "value": [-1, -120], "trigger": "immediate"}],
        },
        "Масштаб": {
            "icon": "zoom-in-symbolic",
            "clockwise":        [{"key": [EV_KEY.KEY_LEFTCTRL, EV_KEY.KEY_EQUAL], "trigger": "immediate"}],
            "counterclockwise": [{"key": [EV_KEY.KEY_LEFTCTRL, EV_KEY.KEY_MINUS], "trigger": "immediate"}],
        },
        "Вкладки": {
            "enabled": False,
            "icon": "tab-new-symbolic",
            "clockwise":        [{"key": [EV_KEY.KEY_LEFTCTRL, EV_KEY.KEY_TAB], "trigger": "immediate"}],
            "counterclockwise": [{"key": [EV_KEY.KEY_LEFTCTRL, EV_KEY.KEY_LEFTSHIFT, EV_KEY.KEY_TAB], "trigger": "immediate"}],
        },
        "Медиа": {
            "icon": "media-playback-start-symbolic",
            "clockwise":        [{"key": EV_KEY.KEY_NEXTSONG, "trigger": "immediate"}],
            "counterclockwise": [{"key": EV_KEY.KEY_PREVIOUSSONG, "trigger": "immediate"}],
        },
        "История": {
            "icon": "edit-undo-symbolic",
            "clockwise":        [{"key": [EV_KEY.KEY_LEFTCTRL, EV_KEY.KEY_Z], "trigger": "immediate"}],
            "counterclockwise": [{"key": [EV_KEY.KEY_LEFTCTRL, EV_KEY.KEY_LEFTSHIFT, EV_KEY.KEY_Z], "trigger": "immediate"}],
        },
    },
    "none1": {
        "center": [
            {"trigger": "release", "duration": 0.1}
        ],
        "Volume": {
            "icon": "audio-volume-medium-symbolic",
            "treshold": 45,
            "value": "wpctl get-volume @DEFAULT_AUDIO_SINK@ | awk '{printf \"%d\", $2*100}'",
            "unit": "%",
            "clockwise":        [{"command": "wpctl set-volume -l 1.0 @DEFAULT_AUDIO_SINK@ 5%+", "trigger": "immediate"}],
            "counterclockwise": [{"command": "wpctl set-volume -l 1.0 @DEFAULT_AUDIO_SINK@ 5%-", "trigger": "immediate"}],
        },
        "Brightness": {
            "icon": "display-brightness-symbolic",
            "treshold": 45,
            "value": "brightnessctl -m | cut -d, -f4 | tr -d '%'",
            "unit": "%",
            "clockwise":        [{"command": "brightnessctl set 5%+", "trigger": "immediate"}],
            "counterclockwise": [{"command": "brightnessctl set 5%-", "trigger": "immediate"}],
        },
        "Scroll": {
            "icon": "rotation-allowed-symbolic",
            "treshold": 45,
            "clockwise":        [{"key": [EV_REL.REL_WHEEL, EV_REL.REL_WHEEL_HI_RES], "value": [ 1,  120], "trigger": "immediate"}],
            "counterclockwise": [{"key": [EV_REL.REL_WHEEL, EV_REL.REL_WHEEL_HI_RES], "value": [-1, -120], "trigger": "immediate"}],
        },
    },
}
