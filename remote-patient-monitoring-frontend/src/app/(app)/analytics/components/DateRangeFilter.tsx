"use client";

import { DatePickerInput } from "@mantine/dates";
import "dayjs/locale/ru";
import { moscowToday } from "@/lib/moscow-time";

interface DateRangeFilterProps {
    dateFrom: string;
    dateTo: string;
    onChangeDateFrom: (d: string) => void;
    onChangeDateTo: (d: string) => void;
}

export function DateRangeFilter({ dateFrom, dateTo, onChangeDateFrom, onChangeDateTo }: DateRangeFilterProps) {
    return (
        <>
            <DatePickerInput
                label="Начало периода"
                value={dateFrom}
                onChange={d => d && onChangeDateFrom(d)}
                maxDate={dateTo}
                locale="ru"
                valueFormat="DD.MM.YYYY"
            />
            <DatePickerInput
                label="Конец периода"
                value={dateTo}
                onChange={d => d && onChangeDateTo(d)}
                minDate={dateFrom}
                maxDate={moscowToday()}
                locale="ru"
                valueFormat="DD.MM.YYYY"
            />
        </>
    );
}
