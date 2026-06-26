def get_settings(window):
    settings = {
        "use_body": window.chk_use_body.isChecked(),
        "allow_jump": window.chk_allow_jump.isChecked(),
        "close_eod": window.chk_close_eod.isChecked(),
        "limit_period": window.chk_limit_period.isChecked(),
        "close_friday": window.chk_close_friday.isChecked(),

        "candle_count": window.combo_candle_count.currentText(),

        "start_hour": int(window.input_start_hour.text()),
        "start_minute": int(window.input_start_minute.text()),
        "channel_duration": int(window.input_channel_duration.text()),
        "min_candle_height": int(window.input_min_candle_height.text()),
        "max_candle_height": int(window.input_max_candle_height.text()),
        "close_hour": int(window.input_close_hour.text()),
        "days_back": int(window.input_days_back.text()),
        "friday_close_hour": int(window.input_friday_close_hour.text()),

        "entry_amount": float(window.input_entry_amount.text()),
        "spread": float(window.input_spread.text()),
        "first_trade_percent": float(window.input_first_trade_percent.text()),
        "second_trade_percent": float(window.input_second_trade_percent.text()),
        "second_trade_stake": float(window.input_second_trade_stake.text()),
        "take_profit": float(window.input_take_profit.text()),
        "stop_loss": float(window.input_stop_loss.text()),
        
        "multiplier_1": float(window.input_multiplier_1.text()),
        "multiplier_2": float(window.input_multiplier_2.text()),
        "multiplier_3": float(window.input_multiplier_3.text()),
        "multiplier_4": float(window.input_multiplier_4.text()),
        "multiplier_5": float(window.input_multiplier_5.text()),
        "multiplier_6": float(window.input_multiplier_6.text()),
    }
    
    return settings