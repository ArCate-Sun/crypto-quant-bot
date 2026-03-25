@echo off
cd /d C:\Users\sunar\.openclaw\workspace\crypto-quant-bot
call .venv\Scripts\activate
set PYTHONIOENCODING=utf-8

python main.py backtest -s ma_cross --symbol ETHUSDT --start 2024-01-01 --end 2025-01-01 --timeframe 15m
echo ===SEP1===
python main.py backtest -s ma_cross --symbol ETHUSDT --start 2024-01-01 --end 2025-01-01 --timeframe 1h
echo ===SEP2===
python main.py backtest -s ma_cross --symbol ETHUSDT --start 2024-01-01 --end 2025-01-01 --timeframe 4h
echo ===SEP3===
python main.py backtest -s ma_cross --symbol ETHUSDT --start 2024-01-01 --end 2025-01-01 --timeframe 1d
echo ===SEP4===
python main.py backtest -s rsi_bollinger --symbol ETHUSDT --start 2024-01-01 --end 2025-01-01 --timeframe 15m
echo ===SEP5===
python main.py backtest -s rsi_bollinger --symbol ETHUSDT --start 2024-01-01 --end 2025-01-01 --timeframe 1h
echo ===SEP6===
python main.py backtest -s rsi_bollinger --symbol ETHUSDT --start 2024-01-01 --end 2025-01-01 --timeframe 4h
echo ===SEP7===
python main.py backtest -s rsi_bollinger --symbol ETHUSDT --start 2024-01-01 --end 2025-01-01 --timeframe 1d
echo ===SEP8===
python main.py backtest -s macd_combo --symbol ETHUSDT --start 2024-01-01 --end 2025-01-01 --timeframe 15m
echo ===SEP9===
python main.py backtest -s macd_combo --symbol ETHUSDT --start 2024-01-01 --end 2025-01-01 --timeframe 1h
echo ===SEP10===
python main.py backtest -s macd_combo --symbol ETHUSDT --start 2024-01-01 --end 2025-01-01 --timeframe 4h
echo ===SEP11===
python main.py backtest -s macd_combo --symbol ETHUSDT --start 2024-01-01 --end 2025-01-01 --timeframe 1d
echo ===SEP12===
python main.py backtest -s momentum --symbol ETHUSDT --start 2024-01-01 --end 2025-01-01 --timeframe 15m
echo ===SEP13===
python main.py backtest -s momentum --symbol ETHUSDT --start 2024-01-01 --end 2025-01-01 --timeframe 1h
echo ===SEP14===
python main.py backtest -s momentum --symbol ETHUSDT --start 2024-01-01 --end 2025-01-01 --timeframe 4h
echo ===SEP15===
python main.py backtest -s momentum --symbol ETHUSDT --start 2024-01-01 --end 2025-01-01 --timeframe 1d
echo ===SEP16===
python main.py backtest -s grid --symbol ETHUSDT --start 2024-01-01 --end 2025-01-01 --timeframe 15m
echo ===SEP17===
python main.py backtest -s grid --symbol ETHUSDT --start 2024-01-01 --end 2025-01-01 --timeframe 1h
echo ===SEP18===
python main.py backtest -s grid --symbol ETHUSDT --start 2024-01-01 --end 2025-01-01 --timeframe 4h
echo ===SEP19===
python main.py backtest -s grid --symbol ETHUSDT --start 2024-01-01 --end 2025-01-01 --timeframe 1d
echo ===SEP20===
echo ===ALL_DONE===
