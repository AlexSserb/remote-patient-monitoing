"use client";

import dayjs from "dayjs";
import { moscowToday } from "@/lib/moscow-time";
import { useState } from "react";
import { ActionIcon, Alert, Group, Loader, Paper, SimpleGrid, Stack, Title, Tooltip } from "@mantine/core";
import { IconArrowLeft } from "@tabler/icons-react";
import { useRouter } from "next/navigation";
import { useAnalytics } from "../hooks/useAnalytics";
import { MetricsSelector } from "./MetricsSelector";
import { DateRangeFilter } from "./DateRangeFilter";
import { MetricsChart } from "./MetricsChart";
import classes from "../styles/AnalyticsContent.module.css";

function defaultDateFrom(): string {
    return dayjs(moscowToday()).subtract(7, "day").format("YYYY-MM-DD");
}

interface AnalyticsContentProps {
    patientId?: number;
}

export function AnalyticsContent({ patientId }: AnalyticsContentProps) {
    const router = useRouter();
    const [dateFrom, setDateFrom] = useState(defaultDateFrom);
    const [dateTo, setDateTo] = useState(moscowToday);
    const [selectedMetricIds, setSelectedMetricIds] = useState<number[]>([]);

    const { metrics, dataPoints, isLoading, error } = useAnalytics({
        patientId,
        dateFrom,
        dateTo,
        metricIds: selectedMetricIds,
    });

    return (
        <Stack
            px={{ base: "xs", sm: "xl" }}
            pt="md"
            pb="xl"
            gap="md">
            <Group gap="sm">
                <Tooltip label="Назад">
                    <ActionIcon
                        variant="subtle"
                        color="gray"
                        onClick={() => router.back()}
                        aria-label="Назад">
                        <IconArrowLeft />
                    </ActionIcon>
                </Tooltip>
                <Title order={2}>Аналитика</Title>
            </Group>

            {error && <Alert color="red">{error}</Alert>}

            <SimpleGrid
                cols={{ base: 1, sm: 3 }}
                spacing="md">
                <Paper
                    withBorder
                    p="md">
                    <Stack gap="md">
                        <DateRangeFilter
                            dateFrom={dateFrom}
                            dateTo={dateTo}
                            onChangeDateFrom={setDateFrom}
                            onChangeDateTo={setDateTo}
                        />
                        <MetricsSelector
                            metrics={metrics}
                            selectedIds={selectedMetricIds}
                            onChange={setSelectedMetricIds}
                            disabled={isLoading}
                        />
                    </Stack>
                </Paper>

                <Paper
                    withBorder
                    p="md"
                    className={classes.chartSpan}>
                    {isLoading ? (
                        <Group
                            justify="center"
                            h={300}>
                            <Loader />
                        </Group>
                    ) : (
                        <MetricsChart
                            metrics={metrics}
                            selectedIds={selectedMetricIds}
                            dataPoints={dataPoints}
                        />
                    )}
                </Paper>
            </SimpleGrid>
        </Stack>
    );
}
