const TAIPEI_TIME_ZONE = "Asia/Taipei";
const TAIPEI_OFFSET_MS = 8 * 60 * 60 * 1000;

type DateParts = {
  year: number;
  month: number;
  day: number;
};

const taipeiDateFormatter = new Intl.DateTimeFormat("en-US", {
  timeZone: TAIPEI_TIME_ZONE,
  year: "numeric",
  month: "2-digit",
  day: "2-digit",
});

function datePartsInTaipei(value: Date): DateParts {
  const parts = Object.fromEntries(
    taipeiDateFormatter.formatToParts(value).map(({ type, value: partValue }) => [
      type,
      partValue,
    ]),
  );

  return {
    year: Number(parts.year),
    month: Number(parts.month),
    day: Number(parts.day),
  };
}

function datePartsToInput({ year, month, day }: DateParts): string {
  return [year, month, day]
    .map((value, index) => (index === 0 ? String(value).padStart(4, "0") : String(value).padStart(2, "0")))
    .join("-");
}

function parseDateInput(dateInput: string): DateParts {
  const match = /^(\d{4})-(\d{2})-(\d{2})$/.exec(dateInput);
  if (!match) {
    throw new RangeError("Date input must use YYYY-MM-DD format");
  }

  const parts = {
    year: Number(match[1]),
    month: Number(match[2]),
    day: Number(match[3]),
  };
  const calendarDate = new Date(0);
  calendarDate.setUTCFullYear(parts.year, parts.month - 1, parts.day);
  calendarDate.setUTCHours(0, 0, 0, 0);

  if (
    calendarDate.getUTCFullYear() !== parts.year ||
    calendarDate.getUTCMonth() !== parts.month - 1 ||
    calendarDate.getUTCDate() !== parts.day
  ) {
    throw new RangeError("Date input is not a valid calendar date");
  }

  return parts;
}

function calendarDateFromParts(parts: DateParts): Date {
  const calendarDate = new Date(0);
  calendarDate.setUTCFullYear(parts.year, parts.month - 1, parts.day);
  calendarDate.setUTCHours(0, 0, 0, 0);
  return calendarDate;
}

/** Convert a Taipei calendar date into its exclusive UTC expiry instant. */
export function dateInputToExpiryIso(dateInput: string): string {
  const nextDate = calendarDateFromParts(parseDateInput(dateInput));
  nextDate.setUTCDate(nextDate.getUTCDate() + 1);
  return new Date(nextDate.getTime() - TAIPEI_OFFSET_MS)
    .toISOString()
    .replace(".000Z", "Z");
}

/** Return the last valid Taipei calendar date represented by an exclusive expiry. */
export function expiryIsoToDateInput(expiresAt: string): string {
  const expiry = new Date(expiresAt);
  if (Number.isNaN(expiry.getTime())) {
    throw new RangeError("Expiry must be a valid datetime");
  }

  return datePartsToInput(datePartsInTaipei(new Date(expiry.getTime() - 1)));
}

export function formatExpiryDate(expiresAt: string): string {
  return expiryIsoToDateInput(expiresAt).replaceAll("-", "/");
}

export function defaultExpiryDate(now = new Date()): string {
  const nextMonth = calendarDateFromParts(datePartsInTaipei(now));
  nextMonth.setUTCMonth(nextMonth.getUTCMonth() + 1);
  return datePartsToInput({
    year: nextMonth.getUTCFullYear(),
    month: nextMonth.getUTCMonth() + 1,
    day: nextMonth.getUTCDate(),
  });
}
