import { useEffect, useMemo, useState } from "react";
import { createRoot } from "react-dom/client";
import "./style.css";

type User = { id: string; email: string; full_name: string; first_name?: string | null; last_name?: string | null; avatar_url?: string | null; global_role?: string; approval_status?: string; is_active?: boolean; last_login_at?: string | null; created_at?: string };
type UserSession = { id: string; user_id: string; impersonator_id?: string | null; expires_at: string; revoked_at: string | null; user_agent: string | null; ip: string | null; created_at: string };
type AuditEvent = { id: string; action: string; actor_id: string | null; subject_user_id: string | null; details: Record<string, unknown>; created_at: string };
type Project = { id: string; name: string; description: string | null; profile_id: string; status: string };
type ProjectMember = { id: string; user_id: string; email: string; full_name: string; role: string; created_at: string };
type Profile = { id: string; name: string; description: string | null; confidence_threshold: number };
type Document = { id: string; original_filename: string; mime_type: string; size_bytes: number; status: string; created_at: string };
type Entity = { id: string; document_id: string; document_filename: string; surface_text: string; normalized_value?: string | null; entity_type: string; confidence: number; status: string; char_start: number; char_end: number; strategy: string | null; replacement: string | null; occurrence_count?: number };
type Review = { id: string; action: string; comment: string | null; proposed_surface_text: string | null; applied_at: string | null; rejected_at?: string | null };
type EntityPage = { items: Entity[]; total: number };

const API = "/api";
const getToken = () => sessionStorage.getItem("appanonym_access_token");
type AuthTokens = { access_token: string; refresh_token: string };
let refreshInFlight: Promise<AuthTokens | null> | null = null;

function renewSessionTokens(): Promise<AuthTokens | null> {
  if (refreshInFlight) return refreshInFlight;
  refreshInFlight = (async () => {
    const refresh = sessionStorage.getItem("appanonym_refresh_token");
    if (!refresh) return null;
    try {
      const renewed = await fetch(API + "/auth/refresh", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ refresh_token: refresh }),
      });
      if (!renewed.ok) {
        sessionStorage.removeItem("appanonym_access_token");
        sessionStorage.removeItem("appanonym_refresh_token");
        return null;
      }
      const tokens = await renewed.json() as AuthTokens;
      sessionStorage.setItem("appanonym_access_token", tokens.access_token);
      sessionStorage.setItem("appanonym_refresh_token", tokens.refresh_token);
      return tokens;
    } catch {
      sessionStorage.removeItem("appanonym_access_token");
      sessionStorage.removeItem("appanonym_refresh_token");
      return null;
    } finally {
      refreshInFlight = null;
    }
  })();
  return refreshInFlight;
}

async function api<T>(path: string, options: RequestInit = {}): Promise<T> {
  const headers = new Headers(options.headers);
  const token = getToken();
  if (token) headers.set("Authorization", "Bearer " + token);
  if (options.body && !(options.body instanceof FormData) && !headers.has("Content-Type")) headers.set("Content-Type", "application/json");
  let response = await fetch(API + path, { ...options, headers });
  if (response.status === 401 && !["/auth/login", "/auth/refresh", "/auth/logout"].includes(path)) {
    const tokens = await renewSessionTokens();
    if (tokens) {
      headers.set("Authorization", "Bearer " + tokens.access_token);
      response = await fetch(API + path, { ...options, headers });
    }
  }
  if (!response.ok) {
    let message = "Erreur " + response.status;
    try { const body = await response.json() as { detail?: string }; if (body.detail) message = body.detail; } catch { /* Non-JSON response. */ }
    throw new Error(message);
  }
  if (response.status === 204) return undefined as T;
  return response.json() as Promise<T>;
}
const formatBytes = (n: number) => n < 1024 * 1024 ? (n / 1024).toFixed(0) + " Ko" : (n / 1024 / 1024).toFixed(1) + " Mo";
const labels: Record<string, string> = { suggested: "À vérifier", accepted: "Validée", rejected: "Rejetée", edited: "Corrigée" };
async function loadAllProjectEntities(projectId: string): Promise<Entity[]> {
  const pageSize = 100;
  const first = await api<EntityPage>("/projects/" + projectId + "/entities?limit=" + pageSize + "&offset=0");
  const items = [...first.items];
  for (let offset = pageSize; offset < first.total; offset += pageSize) {
    const page = await api<EntityPage>("/projects/" + projectId + "/entities?limit=" + pageSize + "&offset=" + offset);
    items.push(...page.items);
  }
  return items;
}

function App() {
  const [user, setUser] = useState<User | null>(null);
  const [projects, setProjects] = useState<Project[]>([]);
  const [pendingUsers, setPendingUsers] = useState<User[]>([]);
  const [adminUsers, setAdminUsers] = useState<User[]>([]);
  const [managedSessions, setManagedSessions] = useState<UserSession[]>([]);
  const [sessionUser, setSessionUser] = useState<User | null>(null);
  const [isImpersonating, setIsImpersonating] = useState(false);
  const [impersonatedName, setImpersonatedName] = useState("");
  const [auditEvents, setAuditEvents] = useState<AuditEvent[]>([]);
  const [profileFirstName, setProfileFirstName] = useState("");
  const [profileLastName, setProfileLastName] = useState("");
  const [avatarPreview, setAvatarPreview] = useState("");
  const [currentPassword, setCurrentPassword] = useState("");
  const [newPassword, setNewPassword] = useState("");
  const [confirmPassword, setConfirmPassword] = useState("");
  const [profiles, setProfiles] = useState<Profile[]>([]);
  const [project, setProject] = useState<Project | null>(null);
  const [projectMembers, setProjectMembers] = useState<ProjectMember[]>([]);
  const [page, setPage] = useState<"dashboard" | "projects" | "documents" | "profile" | "users" | "audit">("dashboard");
  const [currentRole, setCurrentRole] = useState("");
  const [documents, setDocuments] = useState<Document[]>([]);
  const [entities, setEntities] = useState<Entity[]>([]);
  const [selectedDocument, setSelectedDocument] = useState("all");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [firstName, setFirstName] = useState("");
  const [lastName, setLastName] = useState("");
  const [registerMode, setRegisterMode] = useState(false);
  const [projectName, setProjectName] = useState("");
  const [projectDescription, setProjectDescription] = useState("");
  const [profileId, setProfileId] = useState("");
  const [files, setFiles] = useState<FileList | null>(null);
  const [comments, setComments] = useState<Record<string, string>>({});
  const [corrections, setCorrections] = useState<Record<string, string>>({});
  const [reviews, setReviews] = useState<Record<string, Review[]>>({});
  const [busy, setBusy] = useState(false);
  const [busyAction, setBusyAction] = useState("");
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const groupedProjectEntities = useMemo(() => {
    const groups = new Map<string, Entity>();
    for (const entity of entities) {
      // Group identical detected values only within the same document, type and review status.
      // Every underlying occurrence remains in the API and is retained for export.
      const key = [entity.document_id, entity.entity_type, entity.status, (entity.normalized_value || entity.surface_text).normalize("NFKC").trim().replace(/\\s+/g, " ").toLocaleLowerCase("fr")].join("|");
      const existing = groups.get(key);
      if (existing) existing.occurrence_count = (existing.occurrence_count || 1) + 1;
      else groups.set(key, { ...entity, occurrence_count: 1 });
    }
    return [...groups.values()];
  }, [entities]);
  const visibleEntities = useMemo(
    () => selectedDocument === "all" ? groupedProjectEntities : groupedProjectEntities.filter(e => e.document_id === selectedDocument),
    [groupedProjectEntities, selectedDocument],
  );
  const canReview = ["reviewer", "editor", "admin", "owner"].includes(currentRole);

  useEffect(() => {
    let objectUrl = "";
    if (!user?.avatar_url) {
      setAvatarPreview("");
      return;
    }
    const token = getToken();
    fetch(API + user.avatar_url, { headers: token ? { Authorization: "Bearer " + token } : {} })
      .then(response => {
        if (!response.ok) throw new Error("Photo indisponible");
        return response.blob();
      })
      .then(blob => {
        objectUrl = URL.createObjectURL(blob);
        setAvatarPreview(objectUrl);
      })
      .catch(() => setAvatarPreview(""));
    return () => { if (objectUrl) URL.revokeObjectURL(objectUrl); };
  }, [user?.id, user?.avatar_url]);

  async function uploadMyAvatar(event: React.ChangeEvent<HTMLInputElement>) {
    const file = event.target.files?.[0];
    if (!file) return;
    setBusyAction("avatar"); setError(""); setNotice("");
    try {
      const form = new FormData();
      form.append("file", file);
      const updated = await api<User>("/auth/me/avatar", { method: "PUT", body: form });
      setUser(updated);
      setNotice("Photo de profil mise à jour.");
    } catch (e) {
      setError(e instanceof Error ? e.message : "Envoi de la photo impossible");
    } finally {
      setBusyAction("");
      event.target.value = "";
    }
  }

  async function deleteMyAvatar() {
    setBusyAction("avatar"); setError(""); setNotice("");
    try {
      const updated = await api<User>("/auth/me/avatar", { method: "DELETE" });
      setUser(updated);
      setAvatarPreview("");
      setNotice("Photo de profil supprimée.");
    } catch (e) {
      setError(e instanceof Error ? e.message : "Suppression de la photo impossible");
    } finally {
      setBusyAction("");
    }
  }

  async function refreshAdminUsers() {
    const [pending, allUsers] = await Promise.all([
      api<User[]>("/admin/users/pending"),
      api<User[]>("/admin/users"),
    ]);
    setPendingUsers(pending);
    setAdminUsers(allUsers);
  }
  async function loadWorkspace() {
    const [me, projectList, profileList] = await Promise.all([api<User>("/auth/me"), api<Project[]>("/projects"), api<Profile[]>("/profiles")]);
    setUser(me); setProjects(projectList); setProfiles(profileList);
    const takingOver = Boolean(sessionStorage.getItem("appanonym_impersonator_access_token"));
    setIsImpersonating(takingOver);
    setImpersonatedName(takingOver ? me.full_name : "");
    setProfileFirstName(me.first_name || me.full_name.split(" ")[0] || "");
    setProfileLastName(me.last_name || me.full_name.split(" ").slice(1).join(" "));
    if (me.global_role === "super_admin") {
      const [pending, allUsers, audit] = await Promise.all([api<User[]>("/admin/users/pending"), api<User[]>("/admin/users"), api<AuditEvent[]>("/admin/audit?limit=50")]);
      setPendingUsers(pending); setAdminUsers(allUsers); setAuditEvents(audit);
    }
    setProfileId(current => current || profileList[0]?.id || "");
  }
  async function loadProject(p: Project) {
    setProject(p); setPage("documents"); setSelectedDocument("all"); setReviews({});
    const [docs, allEntities, members] = await Promise.all([
      api<Document[]>("/projects/" + p.id + "/documents"),
      loadAllProjectEntities(p.id),
      api<ProjectMember[]>("/projects/" + p.id + "/members"),
    ]);
    setDocuments(docs); setEntities(allEntities); setProjectMembers(members);
    setCurrentRole(members.find(member => member.user_id === user?.id)?.role || "");
  }
  useEffect(() => {
    if (!getToken()) return;
    loadWorkspace().catch(() => { sessionStorage.removeItem("appanonym_access_token"); sessionStorage.removeItem("appanonym_refresh_token"); });
  }, []);

  async function login(event: React.FormEvent) {
    event.preventDefault(); setBusy(true); setError("");
    try {
      const tokens = await api<{ access_token: string; refresh_token: string }>("/auth/login", { method: "POST", body: JSON.stringify({ email, password }) });
      sessionStorage.setItem("appanonym_access_token", tokens.access_token);
      sessionStorage.setItem("appanonym_refresh_token", tokens.refresh_token);
      await loadWorkspace(); setPassword("");
    } catch (e) { setError(e instanceof Error ? e.message : "Connexion impossible"); }
    finally { setBusy(false); }
  }
  async function register(event: React.FormEvent) {
    event.preventDefault(); setBusy(true); setError(""); setNotice("");
    try {
      await api<User>("/auth/register", {
        method: "POST",
        body: JSON.stringify({ email, first_name: firstName, last_name: lastName, password }),
      });
      setRegisterMode(false); setPassword(""); setFirstName(""); setLastName("");
      setNotice("Votre demande de création de compte a été envoyée. Un super-administrateur global doit l'approuver avant votre première connexion.");
    } catch (e) { setError(e instanceof Error ? e.message : "Inscription impossible"); }
    finally { setBusy(false); }
  }
  async function saveProfile(event: React.FormEvent) {
    event.preventDefault(); setBusyAction("profile"); setError(""); setNotice("");
    try {
      const updated = await api<User>("/auth/me", { method: "PATCH", body: JSON.stringify({ first_name: profileFirstName, last_name: profileLastName }) });
      setUser(updated); setNotice("Profil mis à jour.");
    } catch (e) { setError(e instanceof Error ? e.message : "Mise à jour impossible"); }
    finally { setBusyAction(""); }
  }
  async function deleteMyAccount() {
    if (!window.confirm("Supprimer définitivement votre compte ? Vos projets doivent d'abord être transférés ou supprimés. Cette action est irréversible.")) return;
    setBusyAction("delete-account"); setError(""); setNotice("");
    try {
      await api("/auth/me", { method: "DELETE" });
      sessionStorage.clear(); setUser(null); setProject(null); setPage("dashboard"); setProjects([]);
      setNotice("Votre compte a été supprimé.");
    } catch (e) { setError(e instanceof Error ? e.message : "Suppression impossible"); }
    finally { setBusyAction(""); }
  }
  async function savePassword(event: React.FormEvent) {
    event.preventDefault(); setBusyAction("password"); setError(""); setNotice("");
    try {
      await api("/auth/me/password", { method: "POST", body: JSON.stringify({ current_password: currentPassword, new_password: newPassword, confirm_new_password: confirmPassword }) });
      setCurrentPassword(""); setNewPassword(""); setConfirmPassword("");
      sessionStorage.removeItem("appanonym_access_token"); sessionStorage.removeItem("appanonym_refresh_token");
      setUser(null); setNotice("Mot de passe modifié. Reconnectez-vous avec votre nouveau mot de passe.");
    } catch (e) { setError(e instanceof Error ? e.message : "Modification impossible"); }
    finally { setBusyAction(""); }
  }
  async function startImpersonation(target: User) {
    if (!window.confirm("Prendre en main le compte de " + target.full_name + " ? Toutes les actions réalisées seront journalisées sous votre identité d'administrateur.")) return;
    if (!sessionStorage.getItem("appanonym_access_token") || !sessionStorage.getItem("appanonym_refresh_token")) return;
    setBusyAction("impersonate"); setError(""); setNotice("");
    try {
      const tokens = await api<{ access_token: string; refresh_token: string }>("/admin/users/" + target.id + "/impersonate", { method: "POST" });
      const ownAccess = sessionStorage.getItem("appanonym_access_token");
      const ownRefresh = sessionStorage.getItem("appanonym_refresh_token");
      if (!ownAccess || !ownRefresh) throw new Error("Session administrateur introuvable");
      sessionStorage.setItem("appanonym_impersonator_access_token", ownAccess);
      sessionStorage.setItem("appanonym_impersonator_refresh_token", ownRefresh);
      sessionStorage.setItem("appanonym_access_token", tokens.access_token);
      sessionStorage.setItem("appanonym_refresh_token", tokens.refresh_token);
      setIsImpersonating(true); setImpersonatedName(target.full_name);
      setProject(null); setDocuments([]); setEntities([]);
      await loadWorkspace();
      setNotice("Prise en main du compte de " + target.full_name + " activée.");
    } catch (e) { setError(e instanceof Error ? e.message : "Prise en main impossible"); }
    finally { setBusyAction(""); }
  }
  async function endImpersonation() {
    setBusyAction("end-impersonation"); setError(""); setNotice("");
    try {
      await api("/auth/impersonation/end", { method: "POST" });
    } catch (e) {
      setError(e instanceof Error ? e.message : "Fin de prise en main impossible");
      return;
    }
    const ownAccess = sessionStorage.getItem("appanonym_impersonator_access_token");
    const ownRefresh = sessionStorage.getItem("appanonym_impersonator_refresh_token");
    sessionStorage.removeItem("appanonym_impersonator_access_token");
    sessionStorage.removeItem("appanonym_impersonator_refresh_token");
    if (ownAccess) sessionStorage.setItem("appanonym_access_token", ownAccess);
    if (ownRefresh) sessionStorage.setItem("appanonym_refresh_token", ownRefresh);
    setIsImpersonating(false); setImpersonatedName("");
    setProject(null); setDocuments([]); setEntities([]);
    try { await loadWorkspace(); setPage("users"); setNotice("Vous êtes revenu à votre compte administrateur."); }
    catch (e) { setError(e instanceof Error ? e.message : "Reconnexion administrateur impossible"); }
    finally { setBusyAction(""); }
  }
  async function showUserSessions(target: User) {
    if (sessionUser?.id === target.id) {
      setSessionUser(null);
      setManagedSessions([]);
      return;
    }
    setSessionUser(target); setBusyAction("sessions"); setError("");
    try { setManagedSessions(await api<UserSession[]>("/admin/users/" + target.id + "/sessions")); }
    catch (e) { setError(e instanceof Error ? e.message : "Chargement des sessions impossible"); }
    finally { setBusyAction(""); }
  }
  async function revokeUserSessions(target: User) {
    if (!window.confirm("Déconnecter toutes les sessions de " + target.full_name + " ?")) return;
    setBusyAction("sessions-revoke"); setError(""); setNotice("");
    try {
      await api("/admin/users/" + target.id + "/sessions/revoke", { method: "POST" });
      await showUserSessions(target); setNotice("Toutes les sessions de ce compte ont été révoquées.");
      setAuditEvents(await api<AuditEvent[]>("/admin/audit?limit=50"));
    } catch (e) { setError(e instanceof Error ? e.message : "Révocation impossible"); }
    finally { setBusyAction(""); }
  }
  async function updateManagedUser(target: User, patch: { global_role?: string; is_active?: boolean }) {
    setBusyAction(target.id); setError(""); setNotice("");
    try {
      const updated = await api<User>("/admin/users/" + target.id, { method: "PATCH", body: JSON.stringify(patch) });
      setAdminUsers(current => current.map(item => item.id === target.id ? updated : item));
      setAuditEvents(await api<AuditEvent[]>("/admin/audit?limit=50"));
      setNotice("Compte utilisateur mis à jour.");
    } catch (e) { setError(e instanceof Error ? e.message : "Action impossible"); }
    finally { setBusyAction(""); }
  }
  async function decideRegistration(target: User, decision: "approve" | "reject") {
    setBusyAction(target.id + decision); setError(""); setNotice("");
    try {
      const updated = await api<User>("/admin/users/" + target.id + "/" + decision, { method: "POST" });
      setPendingUsers(current => current.filter(item => item.id !== target.id));
      setAdminUsers(current => current.map(item => item.id === target.id ? updated : item));
      setAuditEvents(await api<AuditEvent[]>("/admin/audit?limit=50"));
      setNotice(decision === "approve" ? "Compte approuvé." : "Inscription refusée.");
    } catch (e) { setError(e instanceof Error ? e.message : "Action impossible"); }
    finally { setBusyAction(""); }
  }
  async function logout() {
    const refresh = sessionStorage.getItem("appanonym_refresh_token");
    try { if (refresh) await api("/auth/logout", { method: "POST", body: JSON.stringify({ refresh_token: refresh }) }); } catch { /* Local logout still proceeds. */ }
    sessionStorage.clear(); setUser(null); setProject(null); setProjects([]); setDocuments([]); setEntities([]);
  }
  async function createProject(event: React.FormEvent) {
    event.preventDefault(); if (!profileId) return;
    setBusy(true); setError("");
    try {
      const p = await api<Project>("/projects", { method: "POST", body: JSON.stringify({ name: projectName, description: projectDescription || null, profile_id: profileId }) });
      setProjects(current => [p, ...current]); setProjectName(""); setProjectDescription(""); await loadProject(p); setNotice("Projet créé.");
    } catch (e) { setError(e instanceof Error ? e.message : "Création impossible"); }
    finally { setBusy(false); }
  }
  async function refreshProject() {
    if (!project) return;
    const [docs, allEntities] = await Promise.all([
      api<Document[]>("/projects/" + project.id + "/documents"),
      loadAllProjectEntities(project.id),
    ]);
    setDocuments(docs); setEntities(allEntities);
  }
  async function uploadDocuments(event: React.FormEvent) {
    event.preventDefault(); if (!project || !files?.length) return;
    setBusy(true); setError(""); setNotice("");
    try {
      const form = new FormData(); Array.from(files).forEach(file => form.append("files", file));
      const result = await api<{ document_count: number }>("/projects/" + project.id + "/documents/upload", { method: "POST", body: form });
      setNotice(result.document_count + " document(s) importé(s)."); setFiles(null);
      const input = document.getElementById("file-input") as HTMLInputElement | null; if (input) input.value = "";
      await refreshProject();
    } catch (e) { setError(e instanceof Error ? e.message : "Import impossible"); }
    finally { setBusy(false); }
  }
  async function runDocumentAction(doc: Document, action: "extract" | "detect") {
    if (!project) return;
    setBusyAction(doc.id + action); setError(""); setNotice("");
    try {
      if (action === "extract") {
        await api("/projects/" + project.id + "/documents/" + doc.id + "/extract", { method: "POST" });
        setNotice("Texte extrait.");
      } else {
        // Detection always starts from a fresh extraction so entity offsets
        // refer to the exact source representation used by the anonymizer.
        const existing = entities.some(entity => entity.document_id === doc.id);
        if (existing && !window.confirm("Ce document possède déjà des détections. Les supprimer avant de refaire l'extraction et la détection ? Les avis et corrections associés seront également supprimés.")) {
          return;
        }
        if (existing) {
          await api("/projects/" + project.id + "/documents/" + doc.id + "/detections", { method: "DELETE" });
        }
        await api("/projects/" + project.id + "/documents/" + doc.id + "/extract", { method: "POST" });
        await api("/projects/" + project.id + "/documents/" + doc.id + "/detect", { method: "POST" });
        setNotice("Extraction et détection terminées. Vérifiez les entités avant l'anonymisation.");
      }
      await refreshProject();
    } catch (e) { setError(e instanceof Error ? e.message : "Traitement impossible"); }
    finally { setBusyAction(""); }
  }
  async function resetDetections(doc: Document) {
    if (!project || !window.confirm("Supprimer les détections, commentaires et propositions de correction de ce document ? Le fichier original sera conservé.")) return;
    setBusyAction(doc.id + "reset"); setError(""); setNotice("");
    try {
      await api("/projects/" + project.id + "/documents/" + doc.id + "/detections", { method: "DELETE" });
      setNotice("Détections et avis associés réinitialisés."); await refreshProject();
    } catch (e) { setError(e instanceof Error ? e.message : "Réinitialisation impossible"); }
    finally { setBusyAction(""); }
  }
  async function reviewEntity(entity: Entity, action: "approve" | "reject" | "comment" | "propose_correction") {
    if (!project) return;
    const proposed = corrections[entity.id]?.trim();
    if (action === "propose_correction" && !proposed) { setError("Saisissez la correction proposée."); return; }
    setBusyAction(entity.id + action); setError(""); setNotice("");
    try {
      await api("/projects/" + project.id + "/entities/" + entity.id + "/reviews", {
        method: "POST", body: JSON.stringify({ action, comment: comments[entity.id]?.trim() || null, ...(action === "propose_correction" ? { proposed_surface_text: proposed } : {}) }),
      });
      setComments(current => ({ ...current, [entity.id]: "" })); setCorrections(current => ({ ...current, [entity.id]: "" }));
      setNotice(action === "approve" ? "Entité et occurrences identiques validées." : action === "reject" ? "Entité et occurrences identiques rejetées." : action === "comment" ? "Commentaire ajouté." : "Correction proposée.");
      await refreshProject();
      if (action === "propose_correction") await loadReviews(entity);
    } catch (e) { setError(e instanceof Error ? e.message : "Action impossible"); }
    finally { setBusyAction(""); }
  }
  async function loadReviews(entity: Entity) {
    if (!project) return;
    try { const result = await api<Review[]>("/projects/" + project.id + "/entities/" + entity.id + "/reviews"); setReviews(current => ({ ...current, [entity.id]: result })); }
    catch (e) { setError(e instanceof Error ? e.message : "Chargement des avis impossible"); }
  }
  async function applyCorrection(entity: Entity, review: Review) {
    if (!project) return;
    setBusyAction(review.id); setError("");
    try {
      await api("/projects/" + project.id + "/entities/" + entity.id + "/reviews/" + review.id + "/apply", { method: "POST" });
      setNotice("Correction acceptée et appliquée."); await refreshProject(); await loadReviews(entity);
    } catch (e) { setError(e instanceof Error ? e.message : "Application impossible"); }
    finally { setBusyAction(""); }
  }
  async function rejectCorrection(entity: Entity, review: Review) {
    if (!project) return;
    setBusyAction(review.id); setError(""); setNotice("");
    try {
      await api("/projects/" + project.id + "/entities/" + entity.id + "/reviews/" + review.id + "/reject-correction", { method: "POST" });
      setNotice("Proposition refusée. Le texte d’origine est conservé.");
      await refreshProject(); await loadReviews(entity);
    } catch (e) { setError(e instanceof Error ? e.message : "Refus impossible"); }
    finally { setBusyAction(""); }
  }
  async function anonymize(doc: Document) {
    if (!project) return;
    setBusyAction(doc.id + "anonymize"); setError(""); setNotice("");
    const ext = doc.original_filename.toLowerCase().split(".").pop();
    const kind = ext === "xlsx" ? "xlsx" : ext === "csv" ? "csv" : "text";
    try {
      await api("/projects/" + project.id + "/documents/" + doc.id + "/prepare-anonymization", { method: "POST" });
      await api("/projects/" + project.id + "/documents/" + doc.id + "/anonymize-" + kind, { method: "POST" });
      const endpoint = kind === "xlsx" ? "anonymized-xlsx" : kind === "csv" ? "anonymized-csv" : "anonymized-text";
      const token = getToken();
      const response = await fetch(API + "/projects/" + project.id + "/documents/" + doc.id + "/" + endpoint, { headers: token ? { Authorization: "Bearer " + token } : {} });
      if (!response.ok) throw new Error("Export impossible (HTTP " + response.status + ")");
      const blob = await response.blob(); const url = URL.createObjectURL(blob);
      const anchor = document.createElement("a"); anchor.href = url; anchor.download = doc.original_filename.replace(/(\.[^.]+)$/, ".anonymized$1");
      document.body.appendChild(anchor); anchor.click(); anchor.remove(); URL.revokeObjectURL(url);
      setNotice("Document anonymisé et téléchargé.");
    } catch (e) { setError(e instanceof Error ? e.message : "Anonymisation impossible"); }
    finally { setBusyAction(""); }
  }

  if (!user) return <div className="login-shell"><div className="login-card"><div className="brand-mark">A</div><div className="eyebrow">PROTECTION DES DONNÉES</div><h1>App<span>Anonym</span></h1><p className="muted">Anonymisez vos documents en gardant le contrôle.</p><form onSubmit={registerMode ? register : login} className="stack">{registerMode && <><label>Prénom<input required minLength={1} maxLength={120} value={firstName} onChange={e => setFirstName(e.target.value)} autoComplete="given-name" /></label><label>Nom<input required minLength={1} maxLength={120} value={lastName} onChange={e => setLastName(e.target.value)} autoComplete="family-name" /></label></>}<label>Adresse e-mail<input type="email" autoComplete="username" required value={email} onChange={e => setEmail(e.target.value)} placeholder="vous@entreprise.fr" /></label><label>Mot de passe<input type="password" autoComplete={registerMode ? "new-password" : "current-password"} minLength={registerMode ? 12 : 1} required value={password} onChange={e => setPassword(e.target.value)} /></label>{error && <div className="alert error">{error}</div>}{notice && <div className="alert success">{notice}</div>}<button disabled={busy}>{busy ? "Veuillez patienter…" : registerMode ? "Créer mon compte" : "Se connecter"} <span>→</span></button></form><button type="button" className="text-button" onClick={() => { setRegisterMode(value => !value); setError(""); setNotice(""); }}>{registerMode ? "J'ai déjà un compte" : "Créer un compte"}</button><div className="login-foot">Tout compte créé doit être approuvé par le super-administrateur global.</div></div></div>;

  return <div className="app-shell">
    <aside className="sidebar"><div className="brand"><div className="brand-mark small">A</div><strong>App<span>Anonym</span></strong></div>
      <div className="side-label">GÉNÉRAL</div>
      <button className={"side-link " + (page === "dashboard" ? "active" : "")} onClick={() => setPage("dashboard")}>⌂ <span>Accueil</span></button>
      <button className={"side-link " + (page === "projects" ? "active" : "")} onClick={() => { setProject(null); setPage("projects"); }}>▦ <span>Mes projets</span></button>
      {project && <><div className="side-label">{project.name}</div><button className={"side-link " + (page === "documents" ? "active" : "")} onClick={() => setPage("documents")}>▤ <span>Documents</span></button></>}
      <div className="side-label">MON COMPTE</div><button className={"side-link " + (page === "profile" ? "active" : "")} onClick={() => setPage("profile")}>◉ <span>Mon profil</span></button>
      {user.global_role === "super_admin" && <><div className="side-label">ADMINISTRATION</div><button className={"side-link " + (page === "users" ? "active" : "")} onClick={() => setPage("users")}>♙ <span>Utilisateurs</span>{pendingUsers.length > 0 && <em>{pendingUsers.length}</em>}</button><button className={"side-link " + (page === "audit" ? "active" : "")} onClick={() => setPage("audit")}>▧ <span>Journal d'activité</span></button></>}
      <div className="side-bottom"><div className="avatar">{avatarPreview ? <img src={avatarPreview} alt="Photo de profil" /> : user.full_name.slice(0, 1).toUpperCase()}</div><div className="user-meta"><strong>{user.full_name}</strong><small>{user.email}</small></div><button className="icon-button" title="Déconnexion" onClick={logout}>↗</button></div></aside>
    <main className="main-area">{isImpersonating && <div className="impersonation-banner"><strong>Prise en main du compte de {impersonatedName}</strong><span>Vos actions sont enregistrées sous votre identité d’administrateur.</span><button disabled={busyAction === "end-impersonation"} onClick={endImpersonation}>{busyAction === "end-impersonation" ? "Retour…" : "Retour à mon compte"}</button></div>}<header className="topbar"><div><div className="eyebrow">PLATEFORME D'ANONYMISATION</div><h1>{{dashboard: "Bonjour, " + user.full_name.split(" ")[0], projects: "Mes projets", documents: project?.name || "Documents", profile: "Mon profil", users: "Gestion des utilisateurs", audit: "Journal d'activité"}[page]}</h1></div><div className="top-actions"><span className="secure-dot">● Environnement sécurisé</span>{project && <button className="secondary" onClick={() => { setProject(null); setPage("projects"); setDocuments([]); setEntities([]); }}>Tous les projets</button>}</div></header>
      <div className="content">
        {error && <div className="alert error">{error}<button onClick={() => setError("")}>×</button></div>}
        {notice && <div className="alert success">{notice}<button onClick={() => setNotice("")}>×</button></div>}
        {page === "profile" && <><section className="panel"><div className="panel-heading"><div><h3>Mon profil</h3><p className="muted">Modifiez vos informations personnelles, votre photo et votre mot de passe.</p></div></div><div className="profile-photo-row"><div className="profile-photo">{avatarPreview ? <img src={avatarPreview} alt="Votre photo de profil" /> : user.full_name.slice(0, 1).toUpperCase()}</div><div className="profile-photo-actions"><strong>Photo de profil</strong><p className="muted">JPEG, PNG ou WebP · 5 Mo maximum.</p><label className="avatar-upload">{busyAction === "avatar" ? "Envoi…" : "Choisir une photo"}<input type="file" accept="image/jpeg,image/png,image/webp" disabled={!!busyAction} onChange={uploadMyAvatar} /></label>{user.avatar_url && <button type="button" className="mini reject" disabled={!!busyAction} onClick={deleteMyAvatar}>Supprimer la photo</button>}</div></div><div className="create-form"><form className="stack" onSubmit={saveProfile}><label>Prénom<input required minLength={1} maxLength={120} value={profileFirstName} onChange={e => setProfileFirstName(e.target.value)} /></label><label>Nom<input required minLength={1} maxLength={120} value={profileLastName} onChange={e => setProfileLastName(e.target.value)} /></label><button disabled={busyAction === "profile"}>{busyAction === "profile" ? "Enregistrement…" : "Enregistrer le profil"}</button></form>{!isImpersonating && <><form className="stack" onSubmit={savePassword}><label>Mot de passe actuel<input type="password" required value={currentPassword} onChange={e => setCurrentPassword(e.target.value)} /></label><label>Nouveau mot de passe (12 caractères minimum)<input type="password" minLength={12} required value={newPassword} onChange={e => setNewPassword(e.target.value)} /></label><label>Confirmer le nouveau mot de passe<input type="password" minLength={12} required value={confirmPassword} onChange={e => setConfirmPassword(e.target.value)} /></label><button disabled={busyAction === "password" || newPassword !== confirmPassword}>{busyAction === "password" ? "Modification…" : "Changer le mot de passe"}</button></form><div className="review-note"><strong>Supprimer mon compte</strong><p className="muted">Vous devez d’abord transférer ou supprimer les projets dont vous êtes propriétaire.</p><button className="mini reject" disabled={!!busyAction} onClick={deleteMyAccount}>Supprimer mon compte</button></div></>}</div></section></>}
        {page === "users" && user.global_role === "super_admin" && <section className="panel"><div className="panel-heading"><div><h3>Administration des utilisateurs</h3><p className="muted">Comptes, rôles globaux et accès à la plateforme.</p></div><div className="action-group"><span className="count-pill">{adminUsers.length} compte(s)</span><button className="secondary" disabled={!!busyAction} onClick={() => refreshAdminUsers().catch(e => setError(e instanceof Error ? e.message : "Actualisation impossible"))}>↻ Actualiser</button></div></div><div className="table-wrap"><table><thead><tr><th>UTILISATEUR</th><th>ÉTAT</th><th>RÔLE GLOBAL</th><th>ACCÈS</th></tr></thead><tbody>{adminUsers.map(target => <tr key={target.id}><td><strong>{target.full_name}</strong><small>{target.email}</small></td><td>{target.approval_status}<small>Dernière connexion : {target.last_login_at ? new Date(target.last_login_at).toLocaleString("fr-FR") : "Jamais"}</small></td><td><select value={target.global_role || "user"} disabled={target.id === user.id || !!busyAction} onChange={e => updateManagedUser(target, { global_role: e.target.value })}><option value="user">Utilisateur</option><option value="super_admin">Super-administrateur</option></select></td><td><div className="action-group"><button className="mini" disabled={!!busyAction} onClick={() => updateManagedUser(target, { is_active: !target.is_active })}>{target.is_active ? "Désactiver" : "Activer"}</button><button className="mini" disabled={!!busyAction} onClick={() => showUserSessions(target)}>{sessionUser?.id === target.id ? "Masquer" : "Sessions"}</button>{target.id !== user.id && target.global_role !== "super_admin" && target.is_active && target.approval_status === "approved" && <button className="mini" disabled={!!busyAction} onClick={() => startImpersonation(target)}>Prendre en main</button>}{target.approval_status === "rejected" && <button className="mini approve" disabled={!!busyAction} onClick={() => decideRegistration(target, "approve")}>Réapprouver</button>}</div></td></tr>)}</tbody></table></div>{sessionUser && <div className="review-note"><strong>Sessions de {sessionUser.full_name}</strong><button className="mini reject" disabled={!!busyAction || sessionUser.id === user.id} onClick={() => revokeUserSessions(sessionUser)}>Révoquer toutes les sessions</button>{managedSessions.length === 0 ? <p className="muted">Aucune session.</p> : managedSessions.map(s => <div key={s.id} className="entity-meta"><span>{s.ip || "IP inconnue"}</span><span>{s.user_agent || "Navigateur inconnu"}</span><span>{s.revoked_at ? "Révoquée" : new Date(s.expires_at) <= new Date() ? "Expirée" : "Active"}</span><span>{s.impersonator_id ? "Prise en main par " + s.impersonator_id : "Session normale"}</span></div>)}</div>}</section>}
        {page === "audit" && user.global_role === "super_admin" && <section className="panel"><div className="panel-heading"><div><h3>Journal d'activité global</h3><p className="muted">Historique consultable des opérations sensibles.</p></div><span className="count-pill">{auditEvents.length} événements</span></div><div className="entity-list">{auditEvents.map(event => <div className="entity-row" key={event.id}><div className="entity-main"><strong>{event.action}</strong><div className="entity-meta"><span>{new Date(event.created_at).toLocaleString("fr-FR")}</span><span>Compte concerné : {event.subject_user_id || "—"}</span><span>Initiateur : {event.actor_id || "Système"}</span>{typeof event.details.method === "string" && <span>{event.details.method} {String(event.details.path || "")}</span>}</div></div></div>)}</div></section>}
        {page === "users" && user.global_role === "super_admin" && <section className="panel"><div className="panel-heading"><div><h3>Inscriptions à approuver</h3><p className="muted">Seul le super-administrateur global peut autoriser l'accès à AppAnonym.</p></div><span className="count-pill">{pendingUsers.length} en attente</span></div>{pendingUsers.length === 0 ? <p className="muted">Aucune demande en attente.</p> : <div className="entity-list">{pendingUsers.map(target => <article className="entity-row" key={target.id}><div className="entity-main"><div className="entity-name">{target.full_name}</div><div className="entity-meta"><span>{target.email}</span><span>Demande du {target.created_at ? new Date(target.created_at).toLocaleDateString("fr-FR") : "—"}</span></div></div><div className="entity-actions"><button className="mini approve" disabled={!!busyAction} onClick={() => decideRegistration(target, "approve")}>Approuver</button><button className="mini reject" disabled={!!busyAction} onClick={() => decideRegistration(target, "reject")}>Refuser</button></div></article>)}</div>}</section>}
        {page === "projects" && !project ? <><section className="section-heading"><div><h2>Vos projets</h2><p className="muted">Retrouvez vos espaces et vos documents.</p></div><span className="count-pill">{projects.length} projet(s)</span></section>
          <div className="project-grid">{projects.map(p => <button className="project-card" key={p.id} onClick={() => loadProject(p).catch(e => setError(e.message))}><div className="project-icon">▤</div><div className="project-card-title">{p.name}</div><p>{p.description || "Aucune description"}</p><div className="project-card-foot"><span>Ouvrir le projet</span><b>→</b></div></button>)}</div>
          <section className="panel create-panel"><div className="panel-heading"><div><h3>Créer un projet</h3><p className="muted">Un espace dédié à un dossier ou à un client.</p></div><span className="orange-symbol">＋</span></div><form onSubmit={createProject} className="create-form"><label>Nom du projet<input required value={projectName} onChange={e => setProjectName(e.target.value)} placeholder="Ex. Dossier comptable 2026" /></label><label>Profil d'anonymisation<select required value={profileId} onChange={e => setProfileId(e.target.value)}>{profiles.map(p => <option key={p.id} value={p.id}>{p.name}</option>)}</select></label><label className="wide">Description (facultatif)<input value={projectDescription} onChange={e => setProjectDescription(e.target.value)} placeholder="Contexte du projet" /></label><div className="wide form-end"><button disabled={busy || !profileId}>{busy ? "Création…" : "Créer le projet"} →</button></div></form></section>
        </> : page === "documents" && project ? <>
          <section className="panel"><div className="panel-heading"><div><h3>Membres du projet</h3><p className="muted">Propriétaire et personnes ayant accès à ce projet.</p></div><span className="count-pill">{projectMembers.length} membre(s)</span></div>{projectMembers.length === 0 ? <p className="muted">Aucun membre trouvé.</p> : <div className="table-wrap"><table><thead><tr><th>PERSONNE</th><th>ADRESSE E-MAIL</th><th>RÔLE</th></tr></thead><tbody>{projectMembers.map(member => <tr key={member.id}><td><strong>{member.full_name}</strong>{member.role === "owner" && <small>Propriétaire du projet</small>}</td><td>{member.email}</td><td><span className="status">{({ owner: "Propriétaire", admin: "Administrateur", editor: "Éditeur", reviewer: "Réviseur", viewer: "Lecteur" } as Record<string, string>)[member.role] || member.role}</span></td></tr>)}</tbody></table></div>}</section>
          <section className="stats-row"><div className="stat-card"><span>DOCUMENTS</span><strong>{documents.length}</strong><small>Dans ce projet</small></div><div className="stat-card"><span>ENTITÉS DÉTECTÉES</span><strong>{entities.length}</strong><small>À contrôler et traiter</small></div><div className="stat-card"><span>À VÉRIFIER</span><strong>{groupedProjectEntities.filter(e => e.status === "suggested").length}</strong><small>Entités distinctes en attente de revue</small></div><div className="stat-card"><span>VALIDÉES</span><strong>{groupedProjectEntities.filter(e => ["accepted", "edited"].includes(e.status)).length}</strong><small>Entités distinctes prêtes à anonymiser</small></div></section>
          <section className="panel"><div className="panel-heading"><div><h3>Importer des documents</h3><p className="muted">Formats acceptés : XLSX, CSV et TXT · 50 Mo maximum par fichier.</p></div><span className="orange-symbol">⇧</span></div><form className="upload-row" onSubmit={uploadDocuments}><input id="file-input" type="file" accept=".xlsx,.csv,.txt" multiple onChange={e => setFiles(e.target.files)} /><button disabled={busy || !files?.length}>{busy ? "Import…" : "Importer les fichiers"} →</button></form></section>
          <section className="panel"><div className="panel-heading"><div><h3>Documents du projet</h3><p className="muted">Extraction, détection et export anonymisé.</p></div><button className="secondary" onClick={() => refreshProject().catch(e => setError(e.message))}>↻ Actualiser</button></div>
            {documents.length === 0 ? <div className="empty-state"><div>▤</div><strong>Aucun document pour le moment</strong><p>Importez un fichier pour commencer le traitement.</p></div> : <div className="table-wrap"><table><thead><tr><th>DOCUMENT</th><th>TAILLE</th><th>STATUT</th><th>TRAITEMENT</th></tr></thead><tbody>{documents.map(doc => <tr key={doc.id}><td><strong>{doc.original_filename}</strong><small>{new Date(doc.created_at).toLocaleString("fr-FR")}</small></td><td>{formatBytes(doc.size_bytes)}</td><td><span className="status">{doc.status}</span></td><td><div className="action-group"><button className="mini" disabled={!!busyAction} onClick={() => runDocumentAction(doc, "detect")}>{busyAction === doc.id + "detect" ? "Extraction + détection…" : "Détecter"}</button>{entities.some(e => e.document_id === doc.id) && <button className="mini reject" disabled={!!busyAction} onClick={() => resetDetections(doc)}>Réinitialiser</button>}<button className="mini primary-mini" disabled={!!busyAction || !entities.some(e => e.document_id === doc.id && ["accepted", "edited"].includes(e.status))} onClick={() => anonymize(doc)}>{busyAction === doc.id + "anonymize" ? "Export…" : "Anonymiser ↓"}</button></div></td></tr>)}</tbody></table></div>}
          </section>
        <section className="panel"><div className="panel-heading review-heading"><div><h3>Revue des entités</h3><p className="muted">Validez, rejetez ou proposez une correction avant l'export.</p></div><select value={selectedDocument} onChange={e => setSelectedDocument(e.target.value)}><option value="all">Tous les documents</option>{documents.map(d => <option key={d.id} value={d.id}>{d.original_filename}</option>)}</select></div>
            {visibleEntities.length === 0 ? <div className="empty-state"><div>◎</div><strong>Aucune entité détectée</strong><p>Lancez l'extraction puis la détection depuis la liste des documents.</p></div> : <div className="entity-list">{visibleEntities.map(entity => <article className="entity-row" key={entity.id}><div className="entity-main"><div className="entity-name">{entity.surface_text}</div>{entity.normalized_value && entity.normalized_value !== entity.surface_text && <div className="entity-meta"><span>Correction retenue : {entity.normalized_value}</span></div>}<div className="entity-meta"><span>{entity.entity_type}</span><span>{entity.document_filename}</span><span>{entity.occurrence_count || 1} occurrence(s) détectée(s)</span><span>Confiance : {Math.round(entity.confidence * 100)} %</span></div></div><span className={"entity-status " + entity.status}>{labels[entity.status] || entity.status}</span>{canReview && <div className="entity-actions"><><button className="mini approve" disabled={!!busyAction || entity.status === "accepted"} onClick={() => reviewEntity(entity, "approve")}>{entity.status === "rejected" ? "✓ Revalider" : "✓ Valider"}</button><button className="mini reject" disabled={!!busyAction || entity.status === "rejected"} onClick={() => reviewEntity(entity, "reject")}>{entity.status === "accepted" || entity.status === "edited" ? "Modifier en rejetée" : "Rejeter"}</button>{entity.status === "suggested" && <><input aria-label="Correction proposée" className="correction-input" placeholder="Correction…" value={corrections[entity.id] || ""} onChange={e => setCorrections(current => ({ ...current, [entity.id]: e.target.value }))} /><button className="mini" disabled={!!busyAction} onClick={() => reviewEntity(entity, "propose_correction")}>Proposer</button></>}</></div>} {canReview && <div className="review-tools"><input placeholder="Commentaire (facultatif)" value={comments[entity.id] || ""} onChange={e => setComments(current => ({ ...current, [entity.id]: e.target.value }))} /><button className="text-button" onClick={() => reviewEntity(entity, "comment")}>Ajouter un commentaire</button><button className="text-button" onClick={() => loadReviews(entity)}>Historique des avis</button></div>}{reviews[entity.id]?.map(r => <div className="review-note" key={r.id}><b>{r.action}</b>{r.comment && <span> — {r.comment}</span>}{r.proposed_surface_text && <span> — Proposition : {r.proposed_surface_text}</span>}{r.action === "propose_correction" && <><span className="review-decision"> — {r.applied_at ? "Acceptée" : r.rejected_at ? "Refusée" : "En attente"}</span>{!r.applied_at && !r.rejected_at && ["owner", "admin", "editor"].includes(currentRole) && <><button className="mini" disabled={!!busyAction} onClick={() => applyCorrection(entity, r)}>Accepter et appliquer</button><button className="mini reject" disabled={!!busyAction} onClick={() => rejectCorrection(entity, r)}>Refuser la proposition</button></>}</>}</div>)}</article>)}</div>}
          </section>
        </> : page === "dashboard" ? <><section className="dashboard-welcome"><div><span className="eyebrow">VOTRE ESPACE</span><h2>Bienvenue sur AppAnonym</h2><p className="muted">Retrouvez rapidement vos projets et poursuivez vos travaux d’anonymisation.</p><button onClick={() => setPage("projects")}>Accéder à mes projets →</button></div><div className="dashboard-summary"><div><strong>{projects.length}</strong><span>Projet(s)</span></div><div><strong>{projects.filter(p => p.status === "active").length}</strong><span>Actifs</span></div></div></section><section className="panel recent-projects"><div className="panel-heading"><div><h3>Projets récents</h3><p className="muted">Reprenez rapidement vos derniers dossiers.</p></div><button className="secondary" onClick={() => setPage("projects")}>Tous les projets →</button></div>{projects.length === 0 ? <div className="empty-state"><strong>Aucun projet pour le moment</strong><p>Créez votre premier projet pour le retrouver ici.</p></div> : <div className="project-grid">{projects.slice(0, 3).map(p => <button className="project-card" key={p.id} onClick={() => loadProject(p).catch(e => setError(e.message))}><div className="project-icon">▤</div><div className="project-card-title">{p.name}</div><p>{p.description || "Aucune description"}</p><div className="project-card-foot"><span>Ouvrir le projet</span><b>→</b></div></button>)}</div>}</section></> : null}
      </div>
    </main>
  </div>;
}

createRoot(document.getElementById("root")!).render(<App />);
