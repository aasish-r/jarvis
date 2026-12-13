import { useRef, useState, type ReactNode } from "react";
import {
  Banner,
  Button,
  Card,
  Chip,
  Divider,
  Drawer,
  EmptyState,
  Field,
  Heading,
  IconButton,
  Input,
  InlineInput,
  LifeAreaChip,
  LoadingText,
  MenuItem,
  MenuLabel,
  MenuSeparator,
  Modal,
  OptionRow,
  Popover,
  ProgressBar,
  SectionLabel,
  Select,
  Text,
  Textarea,
  Toggle,
  ToastProvider,
  useToast,
} from "../ui";
import type { LifeArea } from "../ui";

const LIFE_AREAS: LifeArea[] = ["work", "personal"];

function Section({
  title,
  note,
  children,
}: {
  title: string;
  note: string;
  children: ReactNode;
}) {
  return (
    <Card as="section" padding="lg" className="space-y-4">
      <div>
        <Heading variant="section">{title}</Heading>
        <Text variant="dim" className="mt-1">
          {note}
        </Text>
      </div>
      {children}
    </Card>
  );
}

function ToastDemo() {
  const toast = useToast();
  return (
    <div className="flex flex-wrap gap-2">
      <Button
        size="sm"
        variant="ghost"
        onClick={() => toast({ message: "Saved" })}
      >
        Info toast
      </Button>
      <Button
        size="sm"
        variant="ghost"
        onClick={() =>
          toast({ message: "Couldn't save. Try again.", tone: "danger" })
        }
      >
        Error toast
      </Button>
    </div>
  );
}

export default function DesignSystem() {
  const [modalOpen, setModalOpen] = useState(false);
  const [drawerOpen, setDrawerOpen] = useState(false);
  const [menuOpen, setMenuOpen] = useState(false);
  const [toggled, setToggled] = useState(true);
  const [picked, setPicked] = useState("a");
  const menuAnchor = useRef<HTMLButtonElement>(null);

  return (
    <div className="mx-auto max-w-5xl space-y-6 px-6 py-10">
      <header className="space-y-2">
        <SectionLabel>Design system · look A</SectionLabel>
        <Heading variant="display">One warm language, enforced.</Heading>
        <Text variant="prose" className="max-w-2xl">
          Dev-only reference for every primitive in <code>src/ui</code>. Build
          new UI from these; lint rejects off-system colors, raw hex, arbitrary
          type sizes, and off-system radius or shadow.
        </Text>
      </header>

      <Section
        title="Buttons"
        note="Primary is ink, secondary a muted outline, ghost and text are umber words, danger is red text. All 44px tall."
      >
        <div className="flex flex-wrap items-center gap-3">
          <Button>Primary</Button>
          <Button variant="secondary">Secondary</Button>
          <Button variant="ghost">Ghost</Button>
          <Button variant="gold-outline">Outline</Button>
          <Button variant="danger">Delete</Button>
          <Button variant="text">Text link</Button>
          <Button disabled>Disabled</Button>
        </div>
        <div className="flex flex-wrap items-center gap-3">
          <Button size="sm">Small</Button>
          <Button size="md">Medium</Button>
          <Button size="lg">Large</Button>
          <Button loading>Thinking…</Button>
          <Button variant="secondary" fullWidth>
            Full width
          </Button>
          <IconButton label="Close">✕</IconButton>
        </div>
      </Section>

      <Section
        title="Switch and rows"
        note="Switch is 44 by 24; a row is 56px tall with a hover tint."
      >
        <Toggle checked={toggled} onChange={setToggled} label="Daily summary" />
        <div
          role="radiogroup"
          aria-label="Pick one"
          className="max-w-sm space-y-1"
        >
          {[
            ["a", "Talk about maid"],
            ["b", "Plan Kerala trip"],
          ].map(([id, name]) => (
            <OptionRow
              key={id}
              role="radio"
              aria-checked={picked === id}
              selected={picked === id}
              onClick={() => setPicked(id)}
            >
              <Text variant="body-strong">{name}</Text>
              <Text variant="muted">Personal</Text>
            </OptionRow>
          ))}
        </div>
      </Section>

      <Section
        title="Blocks"
        note="No box: a block on the ground, a hairline on top at most."
      >
        <div className="grid gap-4 sm:grid-cols-3">
          <Card>
            <Heading variant="rail">Default card</Heading>
            <Text variant="body" className="mt-1">
              Body copy in secondary text.
            </Text>
          </Card>
          <Card variant="high">
            <Heading variant="rail">High priority</Heading>
            <Text variant="body" className="mt-1">
              Red hairline on top.
            </Text>
          </Card>
          <Card variant="ai">
            <Heading variant="rail">AI suggested</Heading>
            <Text variant="body" className="mt-1">
              Umber hairline on top.
            </Text>
          </Card>
        </div>
      </Section>

      <Section title="Chips" note="Metadata pills and life-area tags.">
        <div className="flex flex-wrap items-center gap-2">
          <Chip>neutral</Chip>
          <Chip variant="gold">Repeats daily</Chip>
          <Chip variant="danger">high priority</Chip>
          <Chip variant="outline">Skipped</Chip>
          <Chip micro>Task · 2m ago</Chip>
          <Chip shape="rail">Filter: active</Chip>
          {LIFE_AREAS.map((area) => (
            <LifeAreaChip key={area} lifeArea={area} />
          ))}
        </div>
      </Section>

      <Section
        title="Inputs"
        note="44px, labelled, 1px muted line; umber focus ring."
      >
        <div className="grid gap-4 sm:grid-cols-3">
          <Field label="Title">
            <Input placeholder="Start writing…" />
          </Field>
          <Field label="Select">
            <Select defaultValue="">
              <option value="" disabled>
                Choose a goal
              </option>
              <option value="ship">Ship Jarvis MVP</option>
            </Select>
          </Field>
          <Field label="Disabled">
            <Input defaultValue="Read only" disabled />
          </Field>
          <Field label="Inline edit" hint="Enter to save · Esc to cancel">
            <InlineInput defaultValue="Call amma at 9pm" />
          </Field>
          <Field label="Invalid" error="This field is required">
            <Input defaultValue="" invalid />
          </Field>
          <Field label="Notes" className="sm:col-span-2">
            <Textarea rows={2} placeholder="Anything to remember?" />
          </Field>
        </div>
      </Section>

      <Section
        title="Typography"
        note="Fraunces for emotionally weighted text; Inter for operational."
      >
        <div className="space-y-3">
          <Heading variant="display">Good evening, Aasish.</Heading>
          <Heading variant="hero">Your week</Heading>
          <Heading variant="section">What are you carrying from today?</Heading>
          <Heading variant="rail">Your widgets</Heading>
          <Text variant="prose">
            You moved four kilometres. You finished the auth work you started
            yesterday.
          </Text>
          <Text variant="quote">“I’ll call amma tomorrow.”</Text>
          <Text variant="body">Draft the retro doc for Tuesday sync.</Text>
          <Text variant="label">Attached tasks</Text>
          <SectionLabel>What you’ve been tending to</SectionLabel>
          <Divider />
          <div className="flex items-center gap-3">
            <ProgressBar value={60} label="Example progress" />
            <Text variant="muted">60%</Text>
          </div>
        </div>
      </Section>

      <Section title="Empty, loading, notices" note="Missing data is quiet.">
        <div className="grid gap-4 sm:grid-cols-2">
          <div className="space-y-3">
            <EmptyState />
            <EmptyState>No weight logged yet.</EmptyState>
            <LoadingText />
            <Banner>
              <Text variant="body-strong">Reconnect Google Calendar.</Text>
              <Text variant="muted">
                Access expired. Reconnect to keep your days in sync.
              </Text>
            </Banner>
            <Banner tone="danger" variant="inline">
              <Text variant="body">Something went wrong. Try again.</Text>
            </Banner>
          </div>
          <ToastProvider>
            <ToastDemo />
          </ToastProvider>
        </div>
      </Section>

      <Section
        title="Overlays"
        note="One modal with dialog semantics; one anchored popover."
      >
        <div className="flex flex-wrap gap-3">
          <Button variant="ghost" onClick={() => setModalOpen(true)}>
            Open modal
          </Button>
          <Button variant="ghost" onClick={() => setDrawerOpen(true)}>
            Open drawer
          </Button>
          <div className="relative">
            <Button
              ref={menuAnchor}
              variant="ghost"
              onClick={() => setMenuOpen((open) => !open)}
            >
              Open menu
            </Button>
            <Popover
              open={menuOpen}
              onClose={() => setMenuOpen(false)}
              anchorRef={menuAnchor}
              width={180}
            >
              <MenuLabel>Actions</MenuLabel>
              <MenuItem onClick={() => setMenuOpen(false)}>Edit</MenuItem>
              <MenuItem onClick={() => setMenuOpen(false)}>Duplicate</MenuItem>
              <MenuSeparator />
              <MenuItem danger onClick={() => setMenuOpen(false)}>
                Delete
              </MenuItem>
            </Popover>
          </div>
        </div>
      </Section>

      <Modal
        open={modalOpen}
        onClose={() => setModalOpen(false)}
        eyebrow="Memory"
        title="Edit memory"
        size="sm"
        footer={
          <>
            <Button variant="ghost" onClick={() => setModalOpen(false)}>
              Cancel
            </Button>
            <Button onClick={() => setModalOpen(false)}>Save</Button>
          </>
        }
      >
        <Field label="Name">
          <Input defaultValue="Sleep by 11pm" />
        </Field>
        <Text variant="dim" className="mt-3">
          Escape closes, focus is trapped, and the page behind cannot scroll.
        </Text>
      </Modal>

      <Drawer
        open={drawerOpen}
        onClose={() => setDrawerOpen(false)}
        title="Task detail"
      >
        <Text variant="body">Right-anchored drawer content.</Text>
      </Drawer>
    </div>
  );
}
