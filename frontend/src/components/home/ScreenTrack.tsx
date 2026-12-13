import {
  useCallback,
  useRef,
  useState,
  type KeyboardEvent,
  type ReactNode,
} from "react";
import { Button, cn } from "../../ui";

/**
 * Home's screens, swiped like Android: a native CSS scroll-snap track (trackpad
 * two-finger swipe and touch drag need no code), unnamed page dots, and the
 * arrow keys when the track has focus. With one screen there are no dots.
 */
export function ScreenTrack({ screens }: { screens: ReactNode[] }) {
  const trackRef = useRef<HTMLDivElement>(null);
  const [page, setPage] = useState(0);
  const count = screens.length;

  const goTo = useCallback((index: number) => {
    const track = trackRef.current;
    if (!track) return;
    const target = Math.max(0, index);
    if (typeof track.scrollTo === "function") {
      track.scrollTo({ left: target * track.clientWidth, behavior: "smooth" });
    } else {
      track.scrollLeft = target * track.clientWidth;
    }
    setPage(target);
  }, []);

  function onScroll() {
    const track = trackRef.current;
    if (!track || track.clientWidth === 0) return;
    setPage(Math.round(track.scrollLeft / track.clientWidth));
  }

  function onKeyDown(event: KeyboardEvent<HTMLDivElement>) {
    if (event.target !== event.currentTarget) return;
    if (event.key === "ArrowRight") {
      event.preventDefault();
      goTo(Math.min(count - 1, page + 1));
    } else if (event.key === "ArrowLeft") {
      event.preventDefault();
      goTo(Math.max(0, page - 1));
    }
  }

  return (
    <div className="flex min-h-0 flex-1 flex-col">
      {count > 1 ? (
        <div
          className="flex shrink-0 items-center justify-center"
          role="group"
          aria-label={`Screen ${page + 1} of ${count}`}
        >
          {screens.map((_, index) => (
            <Button
              key={index}
              variant="quiet"
              size="sm"
              aria-label={`Go to screen ${index + 1}`}
              aria-current={index === page ? "true" : undefined}
              className="min-w-11 px-0"
              onClick={() => goTo(index)}
            >
              <span
                aria-hidden="true"
                className={cn(
                  "h-2.5 w-2.5 rounded-pill border-[1.5px]",
                  index === page
                    ? "border-text-primary bg-text-primary"
                    : "border-text-nontext",
                )}
              />
            </Button>
          ))}
        </div>
      ) : null}
      <div
        ref={trackRef}
        role="region"
        aria-label="Home screens"
        aria-roledescription="carousel"
        tabIndex={count > 1 ? 0 : undefined}
        data-testid="home-track"
        onScroll={onScroll}
        onKeyDown={onKeyDown}
        className="flex min-h-0 flex-1 snap-x snap-mandatory overflow-x-auto overflow-y-hidden overscroll-x-contain [scrollbar-width:none] [&::-webkit-scrollbar]:hidden"
      >
        {screens.map((screen, index) => (
          <section
            key={index}
            aria-label={`Screen ${index + 1} of ${count}`}
            className="min-h-0 w-full shrink-0 snap-start overflow-y-auto"
          >
            {screen}
          </section>
        ))}
      </div>
    </div>
  );
}
