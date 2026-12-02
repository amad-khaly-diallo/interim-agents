import { useEffect, useRef, useState } from "react";
import { portalErrorMessage } from "../api/portal-client";
import { useBookSlot, usePortalSlots, type PortalSlot } from "../api/portal-queries";
import { ConfirmPanel } from "../components/ConfirmPanel";
import { Empty, QueryStatus } from "../components/states";
import { formatLongDateTime, formatTime, formatWeekday } from "../lib/format";

interface Day {
  label: string;
  slots: PortalSlot[];
}

/** Days in Paris, in the order of the API. Two recruiters free at the same time = one button. */
export function groupByDay(slots: PortalSlot[]): Day[] {
  const days = new Map<string, PortalSlot[]>();
  const seen = new Set<string>();
  for (const slot of slots) {
    const times = `${slot.starts_at}/${slot.ends_at}`;
    if (seen.has(times)) continue;
    seen.add(times);
    const label = formatWeekday(slot.starts_at);
    days.set(label, [...(days.get(label) ?? []), slot]);
  }
  return [...days].map(([label, daySlots]) => ({ label, slots: daySlots }));
}

export function SlotPicker(props: {
  onChoose: () => void;
  onBooked: () => void;
  onFailed: (error: Error) => void;
}) {
  const slots = usePortalSlots();
  const [chosen, setChosen] = useState<PortalSlot | null>(null);
  const root = useRef<HTMLDivElement>(null);
  const title = useRef<HTMLHeadingElement>(null);
  const booking = useBookSlot({
    onBooked: props.onBooked,
    onFailed: (error) => {
      setChosen(null);
      props.onFailed(error);
      title.current?.focus();
    },
  });

  // The summary replaces a list that can be much longer: keep it in view.
  useEffect(() => {
    if (chosen !== null) root.current?.scrollIntoView({ block: "nearest" });
  }, [chosen]);

  return (
    <div ref={root} className="mt-6 scroll-mt-4">
      <h3 ref={title} tabIndex={-1} className="mb-2 text-lg font-bold">
        {chosen === null ? "Choisissez votre créneau" : "Vérifiez votre créneau"}
      </h3>
      {chosen !== null ? (
        <ConfirmPanel
          label="Confirmer le rendez-vous"
          cancelLabel="Changer de créneau"
          pending={booking.isPending}
          onConfirm={() => booking.mutate(chosen.id)}
          onCancel={() => {
            setChosen(null);
            title.current?.focus();
          }}
        >
          <p className="text-lg font-bold first-letter:uppercase">
            {formatLongDateTime(chosen.starts_at)}
          </p>
          <p>Fin prévue à {formatTime(chosen.ends_at)} (heure de Paris)</p>
        </ConfirmPanel>
      ) : (
        <>
          <p className="text-muted">Heures de Paris, sur les 14 prochains jours.</p>
          <QueryStatus query={slots} describe={portalErrorMessage} />
          {slots.data?.length === 0 && (
            <>
              <Empty>Aucun créneau libre pour le moment. Revenez plus tard.</Empty>
              <button
                type="button"
                className="btn btn-secondary"
                disabled={slots.isFetching}
                onClick={() => void slots.refetch()}
              >
                Actualiser les créneaux
              </button>
            </>
          )}
          <div className="mt-4 grid gap-x-3 gap-y-6 md:grid-cols-5">
            {groupByDay(slots.data ?? []).map((day) => (
              <section key={day.label} aria-label={day.label}>
                <h4 className="mb-2 border-b border-line pb-1 font-bold md:text-center">
                  {/* In columns, the weekday has its own line: every column starts level. */}
                  <span className="inline-block first-letter:uppercase md:block">
                    {day.label.split(" ", 1)[0]}
                  </span>{" "}
                  {day.label.slice(day.label.indexOf(" ") + 1)}
                </h4>
                <ul className="grid grid-cols-3 gap-2 md:grid-cols-1">
                  {day.slots.map((slot) => (
                    <li key={slot.id}>
                      <button
                        type="button"
                        className="btn btn-secondary w-full px-2 text-accent"
                        aria-label={`${formatTime(slot.starts_at)}, ${day.label}`}
                        onClick={() => {
                          props.onChoose();
                          setChosen(slot);
                        }}
                      >
                        {formatTime(slot.starts_at)}
                      </button>
                    </li>
                  ))}
                </ul>
              </section>
            ))}
          </div>
        </>
      )}
    </div>
  );
}
