import { useEffect, useRef, useState } from "react";
import { ConsentPanel } from "../components/ConsentPanel";
import { CoachMethodsPanel } from "../components/CoachMethodsPanel";
import { GoogleCalendarPanel } from "../components/GoogleCalendarPanel";
import { MemoryPanel } from "../components/MemoryPanel";
import { NotificationsPanel } from "../components/NotificationsPanel";
import { OAuthCallbackToast } from "../components/OAuthCallbackToast";
import { ProfileForm } from "../components/ProfileForm";
import { WellbeingAndroidCard } from "../components/WellbeingAndroidCard";
import { WellbeingBrowserCard } from "../components/WellbeingBrowserCard";
import { WellbeingDevicesCard } from "../components/WellbeingDevicesCard";
import { WellbeingEraseCard } from "../components/WellbeingEraseCard";
import { WellbeingTrackedItemsCard } from "../components/WellbeingTrackedItemsCard";
import { Heading, Text, cn } from "../ui";

/**
 * The Settings page groups its panels into labelled sections with a sticky
 * index (#202): the pills stay pinned at the top of the scroll container and
 * highlight the section currently in view.
 */
const SECTIONS = [
  { id: "profile", label: "Profile" },
  { id: "coaching", label: "Coaching" },
  { id: "notifications", label: "Notifications" },
  { id: "connections", label: "Connections" },
  { id: "wellbeing", label: "Digital wellbeing" },
  { id: "memory", label: "Memory" },
] as const;

export default function Settings() {
  const navRef = useRef<HTMLElement | null>(null);
  // Null until scroll tracking can compute a current section: without
  // IntersectionObserver no pill is highlighted at all.
  const [activeId, setActiveId] = useState<string | null>(null);

  // Highlight the section the reader is currently in. Without
  // IntersectionObserver (tests, very old browsers) the pills stay plain
  // anchor links — the first one is marked current until scrolling starts.
  useEffect(() => {
    if (typeof IntersectionObserver === "undefined") return;
    const nav = navRef.current;
    if (!nav) return;
    const sections = SECTIONS.map((s) => document.getElementById(s.id)).filter(
      (el): el is HTMLElement => el !== null,
    );
    if (sections.length === 0) return;

    // The page scrolls inside the Side Panel's overflow container, so the
    // scroll position is read from the index's nearest scrollable ancestor.
    let scroller: HTMLElement | null = null;
    for (let node = nav.parentElement; node; node = node.parentElement) {
      if (node instanceof HTMLElement) {
        const overflowY = getComputedStyle(node).overflowY;
        if (overflowY === "auto" || overflowY === "scroll") {
          scroller = node;
          break;
        }
      }
    }

    const update = () => {
      const navBottom = nav.getBoundingClientRect().bottom;
      let current: string = SECTIONS[0].id;
      for (const section of sections) {
        if (section.getBoundingClientRect().top <= navBottom + 1) {
          current = section.id;
        }
      }
      // At the end of the scroll the last section is current, even when a
      // short tail section's top never rises past the index.
      if (
        scroller &&
        scroller.scrollHeight - scroller.scrollTop - scroller.clientHeight <= 8
      ) {
        current = sections[sections.length - 1].id;
      }
      setActiveId(current);
    };

    // Re-run whenever any section crosses the band just under the index.
    const observer = new IntersectionObserver(update, {
      rootMargin: "-80px 0px -75% 0px",
      threshold: 0,
    });
    sections.forEach((section) => observer.observe(section));
    update();
    return () => observer.disconnect();
  }, []);

  return (
    <div>
      <OAuthCallbackToast />

      <div className="mx-auto max-w-2xl px-4 pt-8">
        <Heading variant="hero">Settings</Heading>
        <Text variant="muted" as="p" className="mt-1">
          Your profile, how the coach works with you, and everything Jarvis
          connects to.
        </Text>
      </div>

      <nav
        ref={navRef}
        aria-label="Settings sections"
        className="sticky top-0 z-10 mt-6 border-b border-border-subtle bg-bg-rail"
      >
        <ul className="mx-auto flex max-w-2xl gap-2 overflow-x-auto px-4 py-3">
          {SECTIONS.map((section) => (
            <li key={section.id}>
              <a
                href={`#${section.id}`}
                aria-current={activeId === section.id ? "true" : undefined}
                className={cn(
                  "inline-flex items-center whitespace-nowrap rounded-pill border px-3 py-1 text-label transition-colors",
                  activeId === section.id
                    ? "border-accent-gold bg-accent-gold-pale text-accent-gold-dark"
                    : "border-border-default bg-bg-card text-text-muted hover:bg-bg-chip hover:text-text-primary",
                )}
              >
                {section.label}
              </a>
            </li>
          ))}
        </ul>
      </nav>

      <div className="mx-auto max-w-2xl space-y-10 px-4 pb-12 pt-6">
        <section id="profile" aria-label="Profile" className="scroll-mt-16">
          <ProfileForm />
        </section>

        <section
          id="coaching"
          aria-label="Coaching"
          className="scroll-mt-16 space-y-4"
        >
          <ConsentPanel />
          <CoachMethodsPanel />
        </section>

        <section
          id="notifications"
          aria-label="Notifications"
          className="scroll-mt-16"
        >
          <NotificationsPanel />
        </section>

        <section
          id="connections"
          aria-label="Connections"
          className="scroll-mt-16 space-y-4"
        >
          <GoogleCalendarPanel />
          <WellbeingBrowserCard />
          <WellbeingAndroidCard />
          <WellbeingDevicesCard />
        </section>

        <section
          id="wellbeing"
          aria-label="Digital wellbeing"
          className="scroll-mt-16 space-y-4"
        >
          <WellbeingTrackedItemsCard />
          <WellbeingEraseCard />
        </section>

        <section id="memory" aria-label="Memory" className="scroll-mt-16">
          <MemoryPanel />
        </section>
      </div>
    </div>
  );
}
