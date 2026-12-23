import config
from months import add_months


def estimate_ct_kwh(month, base_eur_mwh):
    peak = base_eur_mwh * config.PEAK_BASE_RATIO[month.month]
    mix = (1 - config.PEAK_SHARE) * base_eur_mwh + config.PEAK_SHARE * peak
    return round((mix + config.FEE_EUR_MWH) / 10, 4)


def consumption_for(window, report):
    known = report.consumption()
    result, reused = {}, []
    for month in window:
        source = month
        while source not in known and source > min(known):
            source = add_months(source, -12)
        if source not in known:
            raise SystemExit(f"{report.path.name} deckt {month:%m/%Y} nicht ab, bitte neu exportieren")
        if source != month:
            reused.append(month)
        result[month] = round(known[source], 3)
    return result, reused
