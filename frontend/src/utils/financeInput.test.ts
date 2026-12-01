import {
  formatDateForInput,
  formatDateForDisplay,
  formatDateTimeForDisplay,
  getLocalExpenseMonth,
  formatCurrencyInput,
  normalizeDateInput,
  parseCurrencyInput,
  parseDateInputToDate,
  parseDateInputToIso,
} from "@/utils/financeInput";

describe("parseCurrencyInput", () => {
  it.each([
    ["R$ 1.234,56", 1234.56],
    ["1234,56", 1234.56],
    ["1234.56", 1234.56],
    ["1,234.56", 1234.56],
    ["1.234", 1234],
  ])("parses %s", (input, expected) => {
    expect(parseCurrencyInput(input)).toBe(expected);
  });

  it.each(["", "R$", "1.2.3", "12,345", "1,23.45", "abc"])(
    "rejects malformed currency %s",
    (input) => {
      expect(parseCurrencyInput(input)).toBeNaN();
    }
  );
});

describe("formatCurrencyInput", () => {
  it.each([
    ["1", "0,01"],
    ["1234", "12,34"],
    ["123456", "1.234,56"],
    ["1.234,56", "1.234,56"],
    ["", ""],
  ])("formats %s as Brazilian currency %s", (input, expected) => {
    expect(formatCurrencyInput(input)).toBe(expected);
  });
});

describe("date input helpers", () => {
  it.each([
    ["07/11/2026", "2026-11-07"],
    ["2026-11-07", "2026-11-07"],
  ])("normalizes %s to ISO", (input, expected) => {
    expect(parseDateInputToIso(input)).toBe(expected);
  });

  it.each(["31/04/2026", "2026-02-29", "7/11/2026", "not-a-date"])(
    "rejects invalid date %s",
    (input) => {
      expect(parseDateInputToIso(input)).toBeNull();
    }
  );

  it("converts valid dates to local Date values and formats date-picker values", () => {
    const date = parseDateInputToDate("2026-11-07");
    expect(date).not.toBeNull();
    expect(formatDateForInput(date!)).toBe("07/11/2026");
    expect(parseDateInputToDate("2026-02-29")).toBeNull();
  });

  it("normalizes ISO timestamps and GMT date strings while preserving unknown text", () => {
    expect(normalizeDateInput("2026-11-07")).toBe("07/11/2026");
    expect(normalizeDateInput("2026-11-07T00:00:00.000Z")).toBe("07/11/2026");
    expect(normalizeDateInput("Sat Nov 07 2026 00:00:00 GMT+0000 (UTC)"))
      .toBe("07/11/2026");
    expect(normalizeDateInput("data desconhecida")).toBe("data desconhecida");
  });

  it("formats ISO dates consistently without timezone shifts", () => {
    expect(formatDateForDisplay("2026-11-07")).toBe("07/11/2026");
    expect(
      formatDateForDisplay("2026-11-07", {
        day: "2-digit",
        month: "long",
        year: "numeric",
      }),
    ).toBe("07 de novembro de 2026");
    expect(formatDateForDisplay("not-a-date")).toBe("not-a-date");
  });

  it("formats database timestamps while respecting explicit timezones", () => {
    expect(formatDateTimeForDisplay("2026-11-07 13:05:18"))
      .toBe("07/11/2026 às 13:05");
    expect(formatDateTimeForDisplay("invalid timestamp")).toBe("invalid timestamp");
  });

  it("supports personal expense record formatting without changing timestamp semantics", () => {
    const options = {
      yearFormat: "2-digit" as const,
      separator: " ",
      invalidValue: "",
    };
    expect(formatDateTimeForDisplay("2026-11-07 13:05:18", options))
      .toBe("07/11/26 13:05");
    expect(formatDateTimeForDisplay("invalid timestamp", options)).toBe("");
  });

  it("converts timestamps with an explicit timezone to the local time", () => {
    const date = new Date("2026-11-07T23:30:00+02:00");
    const expected = new Intl.DateTimeFormat("pt-BR", {
      day: "2-digit",
      month: "2-digit",
      year: "2-digit",
      hour: "2-digit",
      minute: "2-digit",
      hourCycle: "h23",
    }).format(date).replace(", ", " ");

    expect(
      formatDateTimeForDisplay("2026-11-07 23:30:00+02:00", {
        yearFormat: "2-digit",
        separator: " ",
        invalidValue: "",
      }),
    ).toBe(expected);
  });

  it("converts legacy UTC registration timestamps like explicit UTC timestamps", () => {
    const options = { yearFormat: "2-digit" as const, separator: " " };
    const explicit = formatDateTimeForDisplay("2026-12-01T12:21:00Z", options);
    expect(formatDateTimeForDisplay("2026-12-01 12:21:00", {
      ...options,
      assumeUtc: true,
    })).toBe(explicit);
    if (Intl.DateTimeFormat().resolvedOptions().timeZone === "America/Sao_Paulo") {
      expect(explicit).toBe("01/12/26 09:21");
    }
  });

  it("keeps the monthly filter and label in the same local calendar month", () => {
    const now = new Date(2026, 10, 30, 23, 30);
    expect(getLocalExpenseMonth(now)).toEqual({
      year: 2026, month: 11, label: "novembro",
    });
    if (Intl.DateTimeFormat().resolvedOptions().timeZone === "America/Sao_Paulo") {
      expect(now.toISOString()).toBe("2026-12-01T02:30:00.000Z");
    }
  });
});
