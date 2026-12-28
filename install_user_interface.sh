#!/usr/bin/env bash

source non_sudo_check.sh

# ENV VARS
if [ -z "$INSTALL_DIR_PATH" ]; then
    INSTALL_DIR_PATH="/usr/share/asus-dialpad-driver"
fi
if [ -z "$CONFIG_FILE_DIR_PATH" ]; then
    CONFIG_FILE_DIR_PATH="${XDG_CONFIG_HOME:-$HOME/.config}/asus-dialpad-driver"
fi
if [ -z "$CONFIG_FILE_NAME" ]; then
    CONFIG_FILE_NAME="dialpad_dev"
fi
if [ -z "$CONFIG_FILE_PATH" ]; then
    CONFIG_FILE_PATH="$CONFIG_FILE_DIR_PATH/$CONFIG_FILE_NAME"
fi

echo
echo "DialPad User Interface Installation"
echo
echo "You can choose whether to install the DialPad User Interface."
echo "This interface allows you to see what you do on DialPad visually."
echo

USER_INTERFACE=0

read -r -p "Do you want to install the DialPad User Interface? [y/N]" RESPONSE
case "$RESPONSE" in [yY][eE][sS]|[yY])

    source $INSTALL_DIR_PATH/.env/bin/activate
    pip3 install -r requirements.ui.txt

    USER_INTERFACE=1

    sudo install dialpad_ui.py dialpad_ring.py dialpad_shared.py dialpad_settings.py "$INSTALL_DIR_PATH"
    sudo chown -R $USER "$INSTALL_DIR_PATH"

    mkdir -p "$HOME/.local/share/applications"
    cat > "$HOME/.local/share/applications/asus-dialpad-settings.desktop" <<EOF
[Desktop Entry]
Type=Application
Version=1.0
Name=ASUS DialPad Settings
Name[ru]=Настройки ASUS DialPad
Comment=Configure the DialPad ring, gestures and shortcuts
Comment[ru]=Настройка кольца, жестов и шорткатов DialPad
Exec=env QT_QPA_PLATFORM=xcb $INSTALL_DIR_PATH/.env/bin/python3 $INSTALL_DIR_PATH/dialpad_settings.py --config-dir $CONFIG_FILE_DIR_PATH
Icon=input-tablet
Terminal=false
Categories=Settings;HardwareSettings;
Keywords=asus;dialpad;ring;touchpad;shortcuts;
StartupNotify=true
EOF
    if command -v update-desktop-database >/dev/null 2>&1; then
        update-desktop-database "$HOME/.local/share/applications" || true
    fi

    echo

    echo "Enabling DialPad User Interface in configuration..."

    if [ ! -f "$CONFIG_FILE_PATH" ]; then
        echo "[main]" | tee "$CONFIG_FILE_PATH" > /dev/null
    fi

    # check if the setting already exists
    if grep -q "socket_enabled" "$CONFIG_FILE_PATH"; then
        sed -i "s/socket_enabled.*/socket_enabled = 1/" "$CONFIG_FILE_PATH"
    else
        # add new setting under [main] section
        sed -i "/\[main\]/a socket_enabled = 1" "$CONFIG_FILE_PATH"
    fi
esac