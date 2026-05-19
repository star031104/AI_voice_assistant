@echo off
chcp 65001 >nul

cd /d E:\LLM\llama.cpp\build\bin\Release

set MODEL_DIR=E:\LLM\models\Qwen3-Embedding

llama-server.exe ^
 -m "%MODEL_DIR%\Qwen3-Embedding-4B-Q4_K_M.gguf" ^
 --embedding ^
 --pooling last ^
 --alias qwen3-embedding-4b ^
 -ngl auto ^
 -c 8192 ^
 -ub 8192 ^
 -t 10 ^
 --host 0.0.0.0 ^
 --port 8010

pause