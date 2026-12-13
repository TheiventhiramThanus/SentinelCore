import { createFileRoute } from "@tanstack/react-router";
import { useEffect, useMemo, useState, type FormEvent } from "react";
import { UserPlus, Search, Pencil, Trash2, Calendar, Clock, ScanFace } from "lucide-react";
import { toast } from "sonner";
import { AppShell } from "@/components/sc/app-shell";
import { AddMemberModal } from "@/components/sc/add-member-modal";
import { useSystem } from "@/components/sc/system-context";
import { PageHeader, Pill, EmptyState } from "@/components/sc/ui-bits";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import {
  AlertDialog,
  AlertDialogAction,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogHeader,
  AlertDialogTitle,
} from "@/components/ui/alert-dialog";
import { membersService } from "@/lib/api/services";
import { initialMembers, type Member } from "@/lib/demo-data";
import { pageHead } from "@/lib/seo";

export const Route = createFileRoute("/members")({
  head: () =>
    pageHead("Family Members", "Manage registered household members and facial profiles."),
  component: FamilyMembersPage,
});

function FamilyMembersPage() {
  const { backendOnline, refreshSystem } = useSystem();
  const [roster, setRoster] = useState<Member[]>(initialMembers);
  const [search, setSearch] = useState("");
  const [statusFilter, setStatusFilter] = useState<"all" | "active" | "incomplete">("all");
  const [addOpen, setAddOpen] = useState(false);
  const [editing, setEditing] = useState<Member | null>(null);
  const [editName, setEditName] = useState("");
  const [editRel, setEditRel] = useState("");
  const [editNotes, setEditNotes] = useState("");
  const [deleteTarget, setDeleteTarget] = useState<Member | null>(null);

  useEffect(() => {
    if (!backendOnline) {
      setRoster(initialMembers);
      return;
    }
    void membersService
      .list()
      .then(setRoster)
      .catch(() => undefined);
  }, [backendOnline]);

  const filtered = useMemo(() => {
    const q = search.trim().toLowerCase();
    return roster.filter((m) => {
      if (statusFilter !== "all" && m.status !== statusFilter) return false;
      if (!q) return true;
      return (
        m.name.toLowerCase().includes(q) ||
        m.relationship.toLowerCase().includes(q) ||
        m.id.toLowerCase().includes(q)
      );
    });
  }, [roster, search, statusFilter]);

  function openEdit(member: Member) {
    setEditing(member);
    setEditName(member.name);
    setEditRel(member.relationship);
    setEditNotes(member.notes ?? "");
  }

  async function saveEdit(e: FormEvent) {
    e.preventDefault();
    if (!editing || !editName.trim()) return;
    if (backendOnline) {
      try {
        const updated = await membersService.update(editing.id, {
          name: editName.trim(),
          relationship: editRel.trim() || editing.relationship,
          notes: editNotes.trim() || undefined,
        });
        setRoster((prev) => prev.map((m) => (m.id === updated.id ? updated : m)));
        toast.success(`Updated ${updated.name} in local SQLite`);
        setEditing(null);
        return;
      } catch {
        // Fallback below
      }
    }
    setRoster((prev) =>
      prev.map((m) =>
        m.id === editing.id
          ? {
              ...m,
              name: editName.trim(),
              relationship: editRel.trim() || m.relationship,
              notes: editNotes.trim() || undefined,
            }
          : m,
      ),
    );
    toast.success(`Updated ${editName.trim()}`);
    setEditing(null);
  }

  async function confirmDelete() {
    if (!deleteTarget) return;
    if (backendOnline) {
      await membersService.remove(deleteTarget.id).catch(() => undefined);
      void refreshSystem();
    }
    setRoster((prev) => prev.filter((m) => m.id !== deleteTarget.id));
    toast.success(`Removed ${deleteTarget.name} and local facial embeddings`);
    setDeleteTarget(null);
  }

  return (
    <AppShell title="Family Members">
      <PageHeader
        title="Family Members"
        description="Manage locally registered household profiles and facial recognition enrollment (photos and embeddings stay strictly on this device)."
        actions={
          <>
            <Pill t={backendOnline ? "success" : "neutral"}>
              {backendOnline ? "SQLite Local Roster" : "Backend Offline"}
            </Pill>
            <Button onClick={() => setAddOpen(true)}>
              <UserPlus className="size-4" />
              Add Member
            </Button>
          </>
        }
      />

      <div className="mb-5 flex flex-wrap items-center gap-3 rounded-xl border bg-card p-3.5 shadow-xs">
        <div className="relative min-w-[220px] flex-1">
          <Search className="pointer-events-none absolute left-3 top-1/2 size-4 -translate-y-1/2 text-muted-foreground" />
          <Input
            placeholder="Search by name, relationship or member ID..."
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            className="pl-9"
          />
        </div>
        <Select
          value={statusFilter}
          onValueChange={(v) => {
            if (v === "all" || v === "active" || v === "incomplete") setStatusFilter(v);
          }}
        >
          <SelectTrigger className="w-[180px]">
            <SelectValue placeholder="Filter status" />
          </SelectTrigger>
          <SelectContent>
            <SelectItem value="all">All statuses ({roster.length})</SelectItem>
            <SelectItem value="active">
              Active ({roster.filter((m) => m.status === "active").length})
            </SelectItem>
            <SelectItem value="incomplete">
              Incomplete ({roster.filter((m) => m.status === "incomplete").length})
            </SelectItem>
          </SelectContent>
        </Select>
      </div>

      {filtered.length === 0 ? (
        <EmptyState
          title={roster.length === 0 ? "No family members enrolled yet" : "No matching members"}
          text={
            roster.length === 0
              ? "Click Add Member to capture webcam facial samples and enroll your first household member locally."
              : "Adjust your search or status filter."
          }
        />
      ) : (
        <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-3">
          {filtered.map((member) => (
            <article
              key={member.id}
              className="flex flex-col rounded-xl border bg-card p-5 shadow-xs transition-colors hover:border-primary/30"
            >
              <div className="flex items-start justify-between gap-3">
                <div className="flex items-center gap-3">
                  <div
                    className={`grid size-12 shrink-0 place-items-center rounded-full border text-sm font-bold ${member.avatarTone}`}
                  >
                    {member.initials}
                  </div>
                  <div className="min-w-0">
                    <h2 className="truncate font-semibold text-foreground">{member.name}</h2>
                    <p className="text-xs text-muted-foreground">
                      {member.relationship} · {member.id}
                    </p>
                  </div>
                </div>
                <Pill t={member.status === "active" ? "success" : "warning"}>
                  {member.status === "active" ? "Enrolled" : "Incomplete"}
                </Pill>
              </div>

              <dl className="mt-4 space-y-2 border-t pt-3.5 text-xs">
                <div className="flex items-center justify-between">
                  <dt className="flex items-center gap-1.5 text-muted-foreground">
                    <Calendar className="size-3.5" /> Registered
                  </dt>
                  <dd className="font-medium tabular-nums">{member.registered}</dd>
                </div>
                <div className="flex items-center justify-between">
                  <dt className="flex items-center gap-1.5 text-muted-foreground">
                    <Clock className="size-3.5" /> Last recognised
                  </dt>
                  <dd className="font-medium tabular-nums">{member.lastSeen}</dd>
                </div>
                <div className="flex items-center justify-between">
                  <dt className="flex items-center gap-1.5 text-muted-foreground">
                    <ScanFace className="size-3.5" /> Facial samples
                  </dt>
                  <dd className="font-medium tabular-nums">{member.samples} embeddings</dd>
                </div>
              </dl>

              {member.notes && (
                <p className="mt-3 rounded-lg bg-muted/60 px-2.5 py-1.5 text-xs text-muted-foreground">
                  {member.notes}
                </p>
              )}

              <div className="mt-4 flex items-center gap-2 border-t pt-3.5">
                <Button
                  size="sm"
                  variant="outline"
                  className="flex-1"
                  onClick={() => openEdit(member)}
                >
                  <Pencil className="size-3.5" />
                  Edit
                </Button>
                <Button
                  size="sm"
                  variant="outline"
                  className="text-destructive hover:bg-destructive/10 hover:text-destructive"
                  onClick={() => setDeleteTarget(member)}
                >
                  <Trash2 className="size-3.5" />
                  Delete
                </Button>
              </div>
            </article>
          ))}
        </div>
      )}

      <AddMemberModal
        open={addOpen}
        onOpenChange={setAddOpen}
        backendOnline={backendOnline}
        onAdd={(m) => {
          setRoster((prev) => [m, ...prev]);
          void refreshSystem();
        }}
      />

      <Dialog
        open={editing !== null}
        onOpenChange={(o) => {
          if (!o) setEditing(null);
        }}
      >
        <DialogContent className="sm:max-w-md">
          <DialogHeader>
            <DialogTitle>Edit Member Profile</DialogTitle>
            <DialogDescription>Update local household member details.</DialogDescription>
          </DialogHeader>
          <form onSubmit={(e) => void saveEdit(e)} className="space-y-4">
            <div className="space-y-1.5">
              <Label htmlFor="edit-name">Full name</Label>
              <Input
                id="edit-name"
                value={editName}
                onChange={(e) => setEditName(e.target.value)}
                required
              />
            </div>
            <div className="space-y-1.5">
              <Label htmlFor="edit-rel">Relationship</Label>
              <Input
                id="edit-rel"
                value={editRel}
                onChange={(e) => setEditRel(e.target.value)}
                required
              />
            </div>
            <div className="space-y-1.5">
              <Label htmlFor="edit-notes">Notes</Label>
              <Input
                id="edit-notes"
                value={editNotes}
                onChange={(e) => setEditNotes(e.target.value)}
              />
            </div>
            <DialogFooter>
              <Button type="button" variant="outline" onClick={() => setEditing(null)}>
                Cancel
              </Button>
              <Button type="submit">Save changes</Button>
            </DialogFooter>
          </form>
        </DialogContent>
      </Dialog>

      <AlertDialog
        open={deleteTarget !== null}
        onOpenChange={(o) => {
          if (!o) setDeleteTarget(null);
        }}
      >
        <AlertDialogContent>
          <AlertDialogHeader>
            <AlertDialogTitle>Delete {deleteTarget?.name}?</AlertDialogTitle>
            <AlertDialogDescription>
              This removes the member profile and local facial embeddings from SentinelCore. They
              will be treated as an unknown individual until re-enrolled.
            </AlertDialogDescription>
          </AlertDialogHeader>
          <AlertDialogFooter>
            <AlertDialogCancel>Cancel</AlertDialogCancel>
            <AlertDialogAction
              onClick={() => void confirmDelete()}
              className="bg-destructive text-destructive-foreground hover:bg-destructive/90"
            >
              Delete member
            </AlertDialogAction>
          </AlertDialogFooter>
        </AlertDialogContent>
      </AlertDialog>
    </AppShell>
  );
}
