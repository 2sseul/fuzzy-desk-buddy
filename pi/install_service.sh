#!/bin/bash
# 파이가 켜지면 채팅 서버(buddy_pi.py --server)가 자동으로 뜨게 등록
# 사용법 (파이에서): bash ~/pi/install_service.sh
set -e
sudo tee /etc/systemd/system/buddy.service >/dev/null <<UNIT
[Unit]
Description=Fuzzy Desk Buddy chat server
After=network-online.target ollama.service
Wants=network-online.target

[Service]
User=$USER
WorkingDirectory=$HOME/pi
ExecStart=$HOME/buddy-venv/bin/python $HOME/pi/buddy_pi.py --server
Restart=always
RestartSec=5

[Install]
WantedBy=multi-user.target
UNIT
sudo systemctl daemon-reload
sudo systemctl enable --now buddy.service
sleep 4
systemctl --no-pager --lines=5 status buddy.service || true
echo
echo "등록 완료! 이제 파이를 켜기만 하면 채팅 서버가 자동으로 떠요."
echo "로그 보기: journalctl -u buddy -f"
