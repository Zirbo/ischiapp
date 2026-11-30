#! /bin/bash -xe

dpkg-query -W -f='${Status}' python3-tk 2>/dev/null | grep -q 'ok installed' ||
    { echo "Error: python3-tk missing. Run: sudo apt install python3-tk" >&2; exit 1; }

mkdir -p ~/.local/share/ischiapp/
mkdir -p ~/.config/systemd/user/

cp ischiapp.py ~/.local/share/ischiapp/
cp fields.json ~/.local/share/ischiapp/
cp systemd/* ~/.config/systemd/user/

systemctl --user daemon-reload
systemctl --user enable ischiapp.timer