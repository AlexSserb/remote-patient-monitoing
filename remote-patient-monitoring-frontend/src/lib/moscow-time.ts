import dayjs from "dayjs";
import timezone from "dayjs/plugin/timezone";
import utc from "dayjs/plugin/utc";

dayjs.extend(utc);
dayjs.extend(timezone);

export const MOSCOW_TIME_ZONE = "Europe/Moscow";
export const MOSCOW_TIME_LABEL = "Московское время";

export function moscowToday(): string {
    return moscowDate();
}

export function moscowDate(value?: string): string {
    return dayjs(value).tz(MOSCOW_TIME_ZONE).format("YYYY-MM-DD");
}

export function moscowLocalDateTime(value: string): string {
    return dayjs(value).tz(MOSCOW_TIME_ZONE).format("YYYY-MM-DD HH:mm:ss");
}

export function moscowDateTimeToIso(value: string): string {
    return dayjs.tz(value, MOSCOW_TIME_ZONE).toISOString();
}
