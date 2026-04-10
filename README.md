# minicli

ollama run, but the model has hands.

## install

Linux / macOS:
  curl -sSL https://raw.githubusercontent.com/hitlergoyim/minicli/main/install.sh | bash

Termux / AShell:
  pkg install -y python curl && pip install requests
  curl -o ~/orun.py https://raw.githubusercontent.com/hitlergoyim/minicli/main/orun.py
  echo 'alias ollama="python ~/orun.py"' >> ~/.bashrc && source ~/.bashrc

Remote VPS:
  export OLLAMA_HOST=http://your-vps:11434
  ollama run cogito

## usage

  ollama pull cogito
  ollama cogito

  /workspace   live-reload server at localhost:8080
  /see         screenshot -> model sees what it built
  /model x     swap model mid-session
  /system x    mold it
  /save x      save and /load later
  /tools       list tools
  /help        all commands
