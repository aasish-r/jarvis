import { useMemo } from "react";
import { AddedView } from "../components/home/AddedView";
import { ScreenTrack } from "../components/home/ScreenTrack";
import { TodayScreen } from "../components/home/TodayScreen";
import { useSurface } from "../hooks/useSurface";
import { SURFACE_META } from "../lib/surfaces";
import { Heading } from "../ui";

/**
 * Home (`/`): screen 1 is Today, a plain list. Further screens exist only
 * because the owner added a view to them (Add to Home on a Pane); they swipe
 * like Android home screens. No gallery and no edit mode.
 */
export function Home() {
  const { screens, remove } = useSurface("home");
  const addedViewIds = useMemo(
    () =>
      new Set(
        screens.flatMap((screen) => screen.map((entry) => entry.view_id)),
      ),
    [screens],
  );

  const tracks = [
    <TodayScreen key="today" addedViewIds={addedViewIds} />,
    ...screens.map((screen, index) => (
      <div key={`screen-${index}`} className="flex flex-col gap-4">
        {screen.map((entry) => (
          <AddedView
            key={entry.view_id}
            entry={entry}
            surfaceLabel={SURFACE_META.home.label}
            onRemove={(title) => void remove(entry.view_id, title)}
          />
        ))}
      </div>
    )),
  ];

  return (
    <div className="flex min-h-0 min-w-0 flex-1 flex-col" data-testid="home">
      <Heading as="h1" variant="rail" className="sr-only">
        Home
      </Heading>
      <ScreenTrack screens={tracks} />
    </div>
  );
}
