import React, { useState } from "react";
import { Plus, ShieldCheck, Trash2, UserX, UserCheck } from "lucide-react";
import { apiRequest, ApiError } from "@/lib/api";
import { invalidateQueries, useCachedQuery } from "@/lib/queryCache";
import { useAuth } from "@/contexts/AuthContext";
import { Badge, statusBadgeVariant } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { ConfirmDeleteDialog } from "@/components/ui/confirm-dialog";
import { Dialog, DialogContent, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Input, Label } from "@/components/ui/input";
import { Select } from "@/components/ui/select";
import { Skeleton } from "@/components/ui/skeleton";
import { useToast } from "@/components/ui/toast";

interface UserRow {
  id: string;
  full_name: string;
  email: string;
  phone?: string;
  is_active: boolean;
  is_first_login: boolean;
  role: string;
  role_display_name: string;
  permissions: Array<{
    module: string;
    can_view: boolean;
    can_create: boolean;
    can_edit: boolean;
    can_delete: boolean;
    can_export: boolean;
  }>;
}

const MODULES = [
  "dashboard",
  "bookings",
  "calendar",
  "guests",
  "properties",
  "rooms",
  "invoices",
  "payments",
  "staff",
  "attendance",
  "staff_payments",
  "expenses",
  "reports",
  "settings",
];

export function UsersManagementPage() {
  const { user: currentUser } = useAuth();
  const { toast } = useToast();
  const [createOpen, setCreateOpen] = useState(false);
  const [permUser, setPermUser] = useState<UserRow | null>(null);
  const [permDraft, setPermDraft] = useState<UserRow["permissions"]>([]);
  const [deleteTarget, setDeleteTarget] = useState<UserRow | null>(null);

  const [form, setForm] = useState({
    full_name: "",
    email: "",
    password: "",
    phone: "",
    role_name: "staff_admin",
    require_first_login_otp: true,
  });

  const {
    data: usersData,
    isLoading,
    refetch,
  } = useCachedQuery<UserRow[]>(
    "users:list",
    () => apiRequest<UserRow[]>("/users"),
    { staleTime: 30_000 }
  );

  const users = usersData || [];
  const loading = isLoading && !usersData;

  const invalidateUsers = () => {
    invalidateQueries(["users:"]);
    refetch();
  };

  const handleCreate = async (e: React.FormEvent) => {
    e.preventDefault();
    try {
      await apiRequest("/users", { method: "POST", body: JSON.stringify(form) });
      toast({ title: "User created", description: "Account ready. First login will require OTP verification." });
      setCreateOpen(false);
      setForm({ full_name: "", email: "", password: "", phone: "", role_name: "staff_admin", require_first_login_otp: true });
      invalidateUsers();
    } catch (err) {
      toast({ variant: "error", title: "Failed", description: err instanceof ApiError ? err.message : "" });
    }
  };

  const toggleActive = async (u: UserRow) => {
    try {
      await apiRequest(`/users/${u.id}`, { method: "PATCH", body: JSON.stringify({ is_active: !u.is_active }) });
      toast({ title: u.is_active ? "User deactivated" : "User activated" });
      invalidateUsers();
    } catch (err) {
      toast({ variant: "error", title: "Failed", description: err instanceof ApiError ? err.message : "" });
    }
  };

  const openPermissions = (u: UserRow) => {
    setPermUser(u);
    const full = MODULES.map((mod) => {
      const found = u.permissions.find((p) => p.module === mod);
      return (
        found || {
          module: mod,
          can_view: false,
          can_create: false,
          can_edit: false,
          can_delete: false,
          can_export: false,
        }
      );
    });
    setPermDraft(full);
  };

  const togglePerm = (idx: number, key: "can_view" | "can_create" | "can_edit" | "can_delete" | "can_export") => {
    setPermDraft((prev) => prev.map((p, i) => (i === idx ? { ...p, [key]: !p[key] } : p)));
  };

  const savePermissions = async () => {
    if (!permUser) return;
    await apiRequest(`/users/${permUser.id}/permissions`, {
      method: "PUT",
      body: JSON.stringify(permDraft),
    });
    toast({ title: "Permissions updated" });
    setPermUser(null);
    invalidateUsers();
  };

  const handleDeleteUser = async () => {
    if (!deleteTarget) return;
    try {
      await apiRequest(`/users/${deleteTarget.id}`, { method: "DELETE" });
      toast({ title: "User deleted and archived" });
      invalidateUsers();
    } catch (err) {
      toast({ variant: "error", title: "Could not delete user", description: err instanceof ApiError ? err.message : "" });
      throw err;
    }
  };

  return (
    <div className="space-y-6">
      <div className="flex items-center justify-between">
        <div>
          <h1 className="text-2xl font-bold text-slate-900">User & Access Management</h1>
          <p className="text-sm text-slate-500">Create admin accounts, deactivate users, and configure granular module permissions.</p>
        </div>
        <Button onClick={() => setCreateOpen(true)}><Plus className="h-4 w-4" /> Add User</Button>
      </div>

      <Card>
        <div className="overflow-x-auto">
          <table className="w-full text-left border-collapse text-sm">
            <thead>
              <tr className="border-b bg-slate-50 text-xs font-semibold text-slate-600">
                <th className="py-3 px-4">User</th>
                <th className="py-3 px-4">Role</th>
                <th className="py-3 px-4">Status</th>
                <th className="py-3 px-4">OTP Verified</th>
                <th className="py-3 px-4 text-right">Actions</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {loading ? (
                Array.from({ length: 4 }).map((_, idx) => (
                  <tr key={idx}>
                    {Array.from({ length: 5 }).map((__, col) => (
                      <td key={col} className="py-3.5 px-4">
                        <Skeleton className={`h-4 ${col === 4 ? "w-24 ml-auto" : "w-28"}`} />
                      </td>
                    ))}
                  </tr>
                ))
              ) : (
                users.map((u) => (
                <tr key={u.id}>
                  <td className="py-3 px-4">
                    <div className="font-medium text-slate-900">{u.full_name}</div>
                    <div className="text-xs text-slate-500">{u.email}</div>
                  </td>
                  <td className="py-3 px-4 text-xs">{u.role_display_name}</td>
                  <td className="py-3 px-4">
                    <Badge variant={statusBadgeVariant(u.is_active ? "active" : "inactive")}>
                      {u.is_active ? "Active" : "Deactivated"}
                    </Badge>
                  </td>
                  <td className="py-3 px-4 text-xs">{u.is_first_login ? "Pending 1st Login" : "Verified"}</td>
                  <td className="py-3 px-4 text-right space-x-1 whitespace-nowrap">
                    {u.role !== "super_admin" && (
                      <>
                        <Button size="sm" variant="outline" onClick={() => openPermissions(u)}>
                          <ShieldCheck className="h-3.5 w-3.5" /> Permissions
                        </Button>
                        <Button
                          size="sm"
                          variant="ghost"
                          title={u.is_active ? "Deactivate User" : "Activate User"}
                          onClick={() => toggleActive(u)}
                        >
                          {u.is_active ? <UserX className="h-4 w-4 text-amber-600" /> : <UserCheck className="h-4 w-4 text-emerald-600" />}
                        </Button>
                      </>
                    )}
                    {u.id !== currentUser?.id && (
                      <Button size="sm" variant="ghost" title="Delete User" onClick={() => setDeleteTarget(u)}>
                        <Trash2 className="h-4 w-4 text-red-500" />
                      </Button>
                    )}
                  </td>
                </tr>
              ))
              )}
            </tbody>
          </table>
        </div>
      </Card>

      {/* Create User Modal */}
      <Dialog open={createOpen} onOpenChange={setCreateOpen}>
        <DialogContent className="max-w-md">
          <DialogHeader><DialogTitle>Create Admin / Staff User</DialogTitle></DialogHeader>
          <form onSubmit={handleCreate} className="space-y-3">
            <div className="space-y-1"><Label>Full Name *</Label><Input required value={form.full_name} onChange={(e) => setForm({ ...form, full_name: e.target.value })} /></div>
            <div className="space-y-1"><Label>Email *</Label><Input type="email" required value={form.email} onChange={(e) => setForm({ ...form, email: e.target.value })} /></div>
            <div className="space-y-1"><Label>Temporary Password (min 8 chars) *</Label><Input type="password" minLength={8} required value={form.password} onChange={(e) => setForm({ ...form, password: e.target.value })} /></div>
            <div className="space-y-1">
              <Label>Role</Label>
              <Select value={form.role_name} onChange={(e) => setForm({ ...form, role_name: e.target.value })}>
                <option value="staff_admin">Admin / Staff User (Custom Permissions)</option>
                <option value="super_admin">Super Admin / Owner</option>
              </Select>
            </div>
            <label className="flex items-center gap-2 text-xs pt-1">
              <input type="checkbox" checked={form.require_first_login_otp} onChange={(e) => setForm({ ...form, require_first_login_otp: e.target.checked })} />
              Require Email OTP on first login
            </label>
            <Button type="submit" className="w-full">Create Account</Button>
          </form>
        </DialogContent>
      </Dialog>

      {/* Permission Matrix Modal */}
      <Dialog open={Boolean(permUser)} onOpenChange={(o) => !o && setPermUser(null)}>
        <DialogContent className="max-w-2xl">
          <DialogHeader><DialogTitle>Permissions — {permUser?.full_name}</DialogTitle></DialogHeader>
          <div className="overflow-x-auto max-h-96">
            <table className="w-full text-xs border-collapse">
              <thead>
                <tr className="border-b bg-slate-50">
                  <th className="py-2 px-3 text-left">Module</th>
                  <th className="py-2 px-2 text-center">View</th>
                  <th className="py-2 px-2 text-center">Create</th>
                  <th className="py-2 px-2 text-center">Edit</th>
                  <th className="py-2 px-2 text-center">Delete</th>
                  <th className="py-2 px-2 text-center">Export</th>
                </tr>
              </thead>
              <tbody className="divide-y">
                {permDraft.map((p, idx) => (
                  <tr key={p.module}>
                    <td className="py-2 px-3 font-medium capitalize">{p.module.replace("_", " ")}</td>
                    {(["can_view", "can_create", "can_edit", "can_delete", "can_export"] as const).map((k) => (
                      <td key={k} className="py-2 px-2 text-center">
                        <input type="checkbox" checked={p[k]} onChange={() => togglePerm(idx, k)} />
                      </td>
                    ))}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <div className="flex justify-end gap-2 pt-3 border-t">
            <Button variant="outline" onClick={() => setPermUser(null)}>Cancel</Button>
            <Button onClick={savePermissions}>Save Permissions</Button>
          </div>
        </DialogContent>
      </Dialog>

      <ConfirmDeleteDialog
        open={Boolean(deleteTarget)}
        onOpenChange={(v) => !v && setDeleteTarget(null)}
        title={`Delete user "${deleteTarget?.full_name || ""}"?`}
        description="This account will be permanently archived, deactivated, and signed out of all active sessions."
        onConfirm={handleDeleteUser}
      />
    </div>
  );
}
