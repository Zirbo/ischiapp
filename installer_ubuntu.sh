#! /bin/bash -xe

mkdir -p ~/.local/share/ischiapp/
mkdir -p ~/.config/systemd/user/

cp ischiapp.py ~/.local/share/ischiapp/
cp fields.json ~/.local/share/ischiapp/
cp systemd/* ~/.config/systemd/user/

systemctl --user daemon-reload
systemctl --user enable ischiapp.timer