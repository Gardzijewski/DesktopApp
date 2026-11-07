def get_settings(window):
    try:
        is_second_mode = (window.combo_position_mode.currentText() == "Tylko Drugie Pozycje")
        settings = {
            "provider": window.combo_provider.currentText(),
            "position_mode": "second" if is_second_mode else "normal",
            "timeframe": window.combo_timeframe.currentText(),
            "symbol": window.input_symbol.text().strip().upper(),
            "days_back": int(window.input_days_back.text()),

            
            "use_body": window.chk_use_body.isChecked(),
            "allow_jump": window.chk_allow_jump.isChecked(),
            "close_eod": window.chk_close_eod.isChecked(),
            "use_days_limit": window.chk_limit_period.isChecked(),
            "close_friday": window.chk_close_friday.isChecked(),

            "candle_count": window.combo_candle_count.currentText(),

            "start_hour": int(window.input_start_hour.text()),
            "start_minute": int(window.input_start_minute.text()),
            "channel_duration": int(window.input_channel_duration.text()),
            "min_candle_height": float(window.input_min_candle_height.text().replace(",", ".")),
            "max_candle_height": float(window.input_max_candle_height.text().replace(",", ".")),
            "close_hour": int(window.input_close_hour.text()),
            "days_back": int(window.input_days_back.text()),
            "friday_close_hour": int(window.input_friday_close_hour.text()),

            "entry_amount": float(window.input_entry_amount.text().replace(",", ".")),
            "spread": float(window.input_spread.text().replace(",", ".")),
            "first_trade_percent": float(window.input_first_trade_percent.text().replace(",", ".")),
            "second_trade_percent": float(window.input_second_trade_percent.text().replace(",", ".")),
            "second_trade_stake": float(window.input_second_trade_stake.text().replace(",", ".")),
            "take_profit": float(window.input_take_profit.text().replace(",", ".")),
            "stop_loss": float(window.input_stop_loss.text().replace(",", ".")),
            
            "multiplier_1": float(window.input_multiplier_1.text().replace(",", ".")),
            "multiplier_2": float(window.input_multiplier_2.text().replace(",", ".")),
            "multiplier_3": float(window.input_multiplier_3.text().replace(",", ".")),
            "multiplier_4": float(window.input_multiplier_4.text().replace(",", ".")),
            "multiplier_5": float(window.input_multiplier_5.text().replace(",", ".")),
            "multiplier_6": float(window.input_multiplier_6.text().replace(",", ".")),
        }
        return settings

    except ValueError:
        raise ValueError("Blad w formacie")