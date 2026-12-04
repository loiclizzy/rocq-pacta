(* rocq-pacta: export the kernel-level facts a reviewer has to trust.

   For each requested theorem this walks the *statement* (the constant's type),
   never the proof, and records every global it reaches together with a
   canonical serialization of its kernel term. The serialization is what gets
   hashed: it is independent of notations, implicit arguments, coercions,
   scopes and binder names, so two statements hash equal only if the kernel
   sees the same term.

   This file deliberately contains no policy. Which nodes a reviewer must
   read, and which are "subjects" whose body is irrelevant, is decided by the
   CLI from the graph exported here. *)

open Names
open Declarations

(* ---------- minimal JSON ---------- *)

type json =
  | Null
  | B of bool
  | N of int
  | S of string
  | L of json list
  | O of (string * json) list

let write_string buf s =
  Buffer.add_char buf '"';
  String.iter
    (fun c ->
      match c with
      | '"' -> Buffer.add_string buf "\\\""
      | '\\' -> Buffer.add_string buf "\\\\"
      | '\n' -> Buffer.add_string buf "\\n"
      | '\r' -> Buffer.add_string buf "\\r"
      | '\t' -> Buffer.add_string buf "\\t"
      | c when Char.code c < 0x20 ->
        Buffer.add_string buf (Printf.sprintf "\\u%04x" (Char.code c))
      | c -> Buffer.add_char buf c)
    s;
  Buffer.add_char buf '"'

let rec write buf = function
  | Null -> Buffer.add_string buf "null"
  | B b -> Buffer.add_string buf (if b then "true" else "false")
  | N n -> Buffer.add_string buf (string_of_int n)
  | S s -> write_string buf s
  | L l ->
    Buffer.add_char buf '[';
    List.iteri
      (fun i x ->
        if i > 0 then Buffer.add_char buf ',';
        write buf x)
      l;
    Buffer.add_char buf ']'
  | O l ->
    Buffer.add_char buf '{';
    List.iteri
      (fun i (k, v) ->
        if i > 0 then Buffer.add_char buf ',';
        write_string buf k;
        Buffer.add_char buf ':';
        write buf v)
      l;
    Buffer.add_char buf '}'

(* ---------- keys and names ---------- *)

module SSet = Set.Make (String)

type target = TConst of Constant.t | TMind of MutInd.t

(* Keys use canonical kernel names, so module aliases cannot produce two keys
   for one object. *)
let name_of_constant kn = KerName.to_string (Constant.canonical kn)
let name_of_mind mind = KerName.to_string (MutInd.canonical mind)
let key_of_constant kn = "C:" ^ name_of_constant kn
let key_of_mind mind = "M:" ^ name_of_mind mind

(* The library where an object is really defined (canonical name), not the
   module through which it happens to be reachable. *)
let modpath_of_constant kn = KerName.modpath (Constant.canonical kn)
let modpath_of_mind mind = KerName.modpath (MutInd.canonical mind)

(* key -> kernel object, filled while serializing terms *)
let targets : (string, target) Hashtbl.t = Hashtbl.create 997

let rec library_of_modpath = function
  | MPfile dp -> DirPath.to_string dp
  | MPbound _ -> ""
  | MPdot (mp, _) -> library_of_modpath mp

let full_name gr =
  try Libnames.string_of_path (Nametab.path_of_global gr)
  with Not_found -> (
    match gr with
    | GlobRef.ConstRef kn -> Constant.to_string kn
    | GlobRef.IndRef (mind, _) -> MutInd.to_string mind
    | GlobRef.ConstructRef ((mind, _), _) -> MutInd.to_string mind
    | GlobRef.VarRef id -> Id.to_string id)

let qualid_of gr =
  try Some (Nametab.shortest_qualid_of_global Id.Set.empty gr)
  with Not_found -> None

(* The name the printer writes for a reference when nothing shadows it. The
   review desk matches these against the printed text to say, exactly, which
   definition a name stands for: a module alias makes the printed name differ
   from the kernel name, so the kernel name cannot be used for that. *)
let printed_of gr =
  match qualid_of gr with
  | Some q -> [ Libnames.string_of_qualid q ]
  | None -> []

let pp_to_string pp = Pp.string_of_ppcmds pp

let safe_pp f = try pp_to_string (f ()) with e when CErrors.noncritical e -> "<unprintable>"

(* ---------- canonical serialization ---------- *)

let sort_string s =
  if Sorts.is_sprop s then "SProp"
  else if Sorts.is_prop s then "Prop"
  else if Sorts.is_set s then "Set"
  else "Type"

(* Serializes [c] into [buf] and adds every global it mentions to [deps].
   Binder names and universe instances are left out on purpose: they do not
   change what the term means. Universe levels are therefore NOT covered by
   the hash (see README, limitations). *)
let rec canon deps buf c =
  let open Constr in
  let add = Buffer.add_string buf in
  let sub c = canon deps buf c in
  let dep k t =
    if not (Hashtbl.mem targets k) then Hashtbl.add targets k t;
    deps := SSet.add k !deps
  in
  let subs a = Array.iter (fun x -> add " "; sub x) a in
  match kind c with
  | Rel n -> add "#"; add (string_of_int n)
  | Var id -> add "$"; add (Id.to_string id)
  | Meta _ -> add "?meta"
  | Evar _ -> add "?evar"
  | Sort s -> add (sort_string s)
  | Cast (c, _, t) -> add "(cast "; sub c; add " "; sub t; add ")"
  | Prod (_, t, b) -> add "(pi "; sub t; add " "; sub b; add ")"
  | Lambda (_, t, b) -> add "(lam "; sub t; add " "; sub b; add ")"
  | LetIn (_, b, t, c) ->
    add "(let "; sub b; add " "; sub t; add " "; sub c; add ")"
  | App (f, args) -> add "(app "; sub f; subs args; add ")"
  | Const (kn, _) ->
    let k = key_of_constant kn in
    dep k (TConst kn); add k
  | Ind ((mind, i), _) ->
    let k = key_of_mind mind in
    dep k (TMind mind); add k; add "#"; add (string_of_int i)
  | Construct (((mind, i), j), _) ->
    let k = key_of_mind mind in
    dep k (TMind mind);
    add k; add "#"; add (string_of_int i); add "#"; add (string_of_int j)
  | Case (ci, _, params, ((pnames, p), _), iv, c, brs) ->
    let mind, i = ci.ci_ind in
    let k = key_of_mind mind in
    dep k (TMind mind);
    add "(case "; add k; add "#"; add (string_of_int i);
    add " (params"; subs params; add ")";
    add " (ret "; add (string_of_int (Array.length pnames)); add " "; sub p; add ")";
    (match iv with
     | NoInvert -> ()
     | CaseInvert { indices } -> add " (invert"; subs indices; add ")");
    add " "; sub c;
    Array.iter
      (fun (bnames, b) ->
        add " (br "; add (string_of_int (Array.length bnames)); add " "; sub b; add ")")
      brs;
    add ")"
  | Fix ((recs, i), (_, tys, bds)) ->
    add "(fix "; add (string_of_int i); add " (rec";
    Array.iter (fun r -> add " "; add (string_of_int r)) recs;
    add ") (tys"; subs tys; add ") (bds"; subs bds; add "))"
  | CoFix (i, (_, tys, bds)) ->
    add "(cofix "; add (string_of_int i);
    add " (tys"; subs tys; add ") (bds"; subs bds; add "))"
  | Proj (p, _, c) ->
    let mind = Projection.mind p in
    let k = key_of_mind mind in
    dep k (TMind mind);
    add "(proj "; add k; add "."; add (string_of_int (Projection.arg p));
    add " "; sub c; add ")"
  | Int i -> add "int:"; add (Uint63.to_string i)
  | Float f -> add "float:"; add (Float64.to_hex_string f)
  | String s -> add "str:"; add (String.escaped (Pstring.to_string s))
  | Array (_, elems, def, ty) ->
    add "(array (elems"; subs elems; add ") "; sub def; add " "; sub ty; add ")"

let canon_term c =
  let deps = ref SSet.empty in
  let buf = Buffer.create 256 in
  canon deps buf c;
  (Buffer.contents buf, !deps)

(* ---------- kernel facts ---------- *)

let flag_issues (f : typing_flags) =
  List.concat
    [ (if f.check_guarded then [] else [ "guard_checking_off" ]);
      (if f.check_positive then [] else [ "positivity_checking_off" ]);
      (if f.check_universes then [] else [ "universe_checking_off" ]);
      (if f.impredicative_set then [ "impredicative_set" ] else []);
      (if f.allow_uip then [ "definitional_uip" ] else []) ]

(* Does the constant's type live in Prop or SProp? Opaque proofs of
   propositions cannot influence what a statement means; opaque data can. *)
let is_proposition env kn =
  try
    let sigma = Evd.from_env env in
    let sigma, c = Evd.fresh_global env sigma (GlobRef.ConstRef kn) in
    let ty = Retyping.get_type_of env sigma c in
    let q = Retyping.get_sort_quality_of env sigma ty in
    UnivGen.QualityOrSet.is_prop q || UnivGen.QualityOrSet.is_sprop q
  with e when CErrors.noncritical e -> false

(* Is this the type of a type or predicate ([... -> Prop], [... -> Type])?
   Such a constant shapes what statements mean, whoever wrote it. *)
let is_arity env ty =
  try Reduction.is_arity env ty with e when CErrors.noncritical e -> false

let opaque_body cb =
  try
    match Global.body_of_constant_body Library.indirect_accessor cb with
    | Some (c, _, _) -> Some c
    | None -> None
  with e when CErrors.noncritical e -> None

let pr_decl_type env sigma kn (cb : constant_body) =
  safe_pp (fun () ->
      Pp.(hov 2 (Printer.pr_constant env kn ++ str " :" ++ spc ()
                 ++ Printer.pr_ltype_env env sigma cb.const_type)))

(* What [Print x.] shows, including the [Arguments] line. *)
let pr_print env sigma gr =
  match qualid_of gr with
  | None -> "<no name>"
  | Some q ->
    safe_pp (fun () ->
        Prettyp.print_name Library.indirect_accessor env sigma
          (CAst.make (Constrexpr.AN q)) None)

let sset_json s = L (List.map (fun k -> S k) (SSet.elements s))

(* ---------- the term as a tree, for the formula view ----------

   What the review desk draws as mathematics. Nothing here is hashed or
   trusted: it is the kernel term with the parts a reader does not write
   (implicit arguments) taken out, coercions marked, and numerals read back.
   Which constant is "+" or "<=" is decided by the page, from the names.

   [ "v", name ]                        a variable
   [ "c", name, key, coercion ]         a global (constant, inductive, constructor)
   [ "a", head, [args] ]                an application
   [ "all", [[name, type]], body ]      for all (dependent)
   [ "imp", premise, conclusion ]       a non-dependent proposition arrow
   [ "arrow", from, to ]                a non-dependent arrow between types
   [ "fun", [[name, type]], body ]
   [ "let", name, value, body ]
   [ "n", digits ]                      a numeral (nat, N, positive, Z)
   [ "succ", term ]                     S of something that is not a numeral
   [ "sort", "Prop" | "SProp" | "Set" | "Type" ]
   [ "raw", text ]                      anything else (match, fix, ...), printed *)

exception Too_big

let math_limit = 3000

let is_prop_type env sigma t =
  try
    let q = Retyping.get_sort_quality_of env sigma (EConstr.of_constr t) in
    UnivGen.QualityOrSet.is_prop q || UnivGen.QualityOrSet.is_sprop q
  with e when CErrors.noncritical e -> false

let implicit_mask gr =
  try
    match Impargs.implicits_of_global gr with
    | (_, imps) :: _ -> List.map Impargs.is_status_implicit imps
    | [] -> []
  with e when CErrors.noncritical e -> []

let is_coercion gr = try Coercionops.coercion_exists gr with e when CErrors.noncritical e -> false

let ends_with suffix s =
  let n = String.length s and m = String.length suffix in
  n >= m && String.sub s (n - m) m = suffix

(* nat, positive, N and Z written with their constructors, read back as numbers. *)
let rec numeral c =
  let ctor c =
    match Constr.kind c with
    | Constr.Construct _ -> Some (full_name (GlobRef.ConstructRef (fst (Constr.destConstruct c))))
    | _ -> None
  in
  let head, args =
    match Constr.kind c with Constr.App (h, a) -> (h, a) | _ -> (c, [||])
  in
  match ctor head, args with
  | Some n, [||] when ends_with ".nat.O" n || ends_with "Datatypes.O" n -> Some 0
  | Some n, [| x |] when ends_with ".nat.S" n || ends_with "Datatypes.S" n ->
    (match numeral x with Some k when k < max_int -> Some (k + 1) | _ -> None)
  | Some n, [||] when ends_with ".xH" n -> Some 1
  | Some n, [| x |] when ends_with ".xO" n ->
    (match numeral x with Some k when k < max_int / 2 -> Some (2 * k) | _ -> None)
  | Some n, [| x |] when ends_with ".xI" n ->
    (match numeral x with Some k when k < max_int / 2 -> Some (2 * k + 1) | _ -> None)
  | Some n, [||] when ends_with ".N0" n || ends_with ".Z0" n -> Some 0
  | Some n, [| x |] when ends_with ".Npos" n || ends_with ".Zpos" n -> numeral x
  | Some n, [| x |] when ends_with ".Zneg" n ->
    (match numeral x with Some k -> Some (-k) | None -> None)
  | _ -> None

let math_term env sigma (c : Constr.t) : json =
  let count = ref 0 in
  let raw env c = L [ S "raw"; S (safe_pp (fun () -> Printer.pr_lconstr_env env sigma c)) ] in
  let fresh na avoid =
    let base =
      match Context.binder_name na with
      | Names.Name id -> id
      | Names.Anonymous -> Names.Id.of_string "x"
    in
    Namegen.next_ident_away base avoid
  in
  let push env avoid na t =
    let id = fresh na avoid in
    let decl = Context.Rel.Declaration.LocalAssum (Context.map_annot (fun _ -> Names.Name id) na, t) in
    (id, Environ.push_rel decl env, Names.Id.Set.add id avoid)
  in
  let global gr key =
    L [ S "c"; S (full_name gr); S key; B (is_coercion gr) ]
  in
  let rec go env avoid c =
    incr count;
    if !count > math_limit then raise Too_big;
    match numeral c with
    | Some k -> L [ S "n"; S (string_of_int k) ]
    | None ->
    match Constr.kind c with
    | Constr.Rel i ->
      (match Context.Rel.Declaration.get_name (Environ.lookup_rel i env) with
       | Names.Name id -> L [ S "v"; S (Names.Id.to_string id) ]
       | Names.Anonymous -> L [ S "v"; S "_" ])
    | Constr.Var id -> L [ S "v"; S (Names.Id.to_string id) ]
    | Constr.Sort s ->
      L [ S "sort";
          S (match s with
             | Sorts.SProp -> "SProp" | Sorts.Prop -> "Prop" | Sorts.Set -> "Set"
             | _ -> "Type") ]
    | Constr.Cast (c, _, _) -> go env avoid c
    | Constr.Const (kn, _) -> global (GlobRef.ConstRef kn) (key_of_constant kn)
    | Constr.Ind ((mind, i), _) -> global (GlobRef.IndRef (mind, i)) (key_of_mind mind)
    | Constr.Construct (((mind, _), _) as cs, _) -> global (GlobRef.ConstructRef cs) (key_of_mind mind)
    | Constr.Prod (na, t, body) when Vars.noccurn 1 body ->
      let t' = go env avoid t in
      let _, env', avoid' = push env avoid na t in
      let tag = if is_prop_type env sigma t then "imp" else "arrow" in
      L [ S tag; t'; go env' avoid' body ]
    | Constr.Prod _ ->
      let rec binders env avoid acc c =
        match Constr.kind c with
        | Constr.Prod (na, t, body) when not (Vars.noccurn 1 body) ->
          let t' = go env avoid t in
          let id, env', avoid' = push env avoid na t in
          binders env' avoid' (L [ S (Names.Id.to_string id); t' ] :: acc) body
        | _ -> (List.rev acc, go env avoid c)
      in
      let bs, body = binders env avoid [] c in
      L [ S "all"; L bs; body ]
    | Constr.Lambda _ ->
      let rec binders env avoid acc c =
        match Constr.kind c with
        | Constr.Lambda (na, t, body) ->
          let t' = go env avoid t in
          let id, env', avoid' = push env avoid na t in
          binders env' avoid' (L [ S (Names.Id.to_string id); t' ] :: acc) body
        | _ -> (List.rev acc, go env avoid c)
      in
      let bs, body = binders env avoid [] c in
      L [ S "fun"; L bs; body ]
    | Constr.LetIn (na, v, t, body) ->
      let v' = go env avoid v in
      let id = fresh na avoid in
      let decl = Context.Rel.Declaration.LocalDef (Context.map_annot (fun _ -> Names.Name id) na, v, t) in
      L [ S "let"; S (Names.Id.to_string id); v';
          go (Environ.push_rel decl env) (Names.Id.Set.add id avoid) body ]
    | Constr.App (h, args) ->
      let gr =
        match Constr.kind h with
        | Constr.Const (kn, _) -> Some (GlobRef.ConstRef kn)
        | Constr.Ind (ind, _) -> Some (GlobRef.IndRef ind)
        | Constr.Construct (cs, _) -> Some (GlobRef.ConstructRef cs)
        | _ -> None
      in
      let mask = match gr with Some gr -> implicit_mask gr | None -> [] in
      let kept = ref [] in
      Array.iteri
        (fun i a ->
          let hidden = match List.nth_opt mask i with Some true -> true | _ -> false in
          if not hidden then kept := go env avoid a :: !kept)
        args;
      let succ =
        match gr with
        | Some (GlobRef.ConstructRef cs) ->
          let n = full_name (GlobRef.ConstructRef cs) in
          Array.length args = 1 && (ends_with ".nat.S" n || ends_with "Datatypes.S" n)
        | _ -> false
      in
      if succ then L [ S "succ"; go env avoid args.(0) ]
      else L [ S "a"; go env avoid h; L (List.rev !kept) ]
    | _ -> raw env c
  in
  (* Free names the term may already use are not given to binders. *)
  let avoid =
    Context.Rel.fold_outside
      (fun d acc ->
        match Context.Rel.Declaration.get_name d with
        | Names.Name id -> Names.Id.Set.add id acc
        | Names.Anonymous -> acc)
      (Environ.rel_context env) ~init:Names.Id.Set.empty
  in
  try go env avoid c with Too_big -> Null | e when CErrors.noncritical e -> Null

let constant_node env sigma kn =
  let cb = Global.lookup_constant kn in
  let gr = GlobRef.ConstRef kn in
  let ty_canon, ty_deps = canon_term cb.const_type in
  let kind, body =
    match cb.const_body with
    | Undef _ -> ("axiom", None)
    | Def c -> ("definition", Some c)
    | OpaqueDef _ ->
      if is_proposition env kn then ("opaque_proof", None)
      else ("opaque_data", opaque_body cb)
    | Primitive _ -> ("primitive", None)
    | Symbol _ -> ("symbol", None)
  in
  let body_canon, body_deps =
    match body with
    | Some c ->
      let s, d = canon_term c in
      (S s, d)
    | None -> (Null, SSet.empty)
  in
  let pretty_full =
    match kind with
    | "definition" -> S (pr_print env sigma gr)
    | _ -> Null
  in
  let node =
    O
      [ ("kind", S kind);
        ("name", S (name_of_constant kn));
        ("library", S (library_of_modpath (modpath_of_constant kn)));
        ("arity", B (is_arity env cb.const_type));
        ("type_canon", S ty_canon);
        ("body_canon", body_canon);
        ("type_deps", sset_json ty_deps);
        ("body_deps", sset_json body_deps);
        ("pretty_type", S (pr_decl_type env sigma kn cb));
        ("pretty_full", pretty_full);
        ("math_type", math_term env sigma cb.const_type);
        ("implicit", L (List.map (fun b -> B b) (implicit_mask gr)));
        ("math_body",
         (match kind, body with
          | "definition", Some c -> math_term env sigma c
          | _ -> Null));
        ("printed", L (List.map (fun n -> S n) (printed_of gr)));
        ("flags", L (List.map (fun f -> S f) (flag_issues cb.const_typing_flags))) ]
  in
  (node, SSet.union ty_deps body_deps)

let mind_node env sigma mind =
  let mib = Global.lookup_mind mind in
  let self = key_of_mind mind in
  let deps = ref SSet.empty in
  let buf = Buffer.create 512 in
  let add = Buffer.add_string buf in
  add "(mind ";
  add
    (match mib.mind_finite with
     | Finite -> "inductive"
     | CoFinite -> "coinductive"
     | BiFinite -> "record");
  add " nparams="; add (string_of_int mib.mind_nparams);
  (* Type and constructor names are hashed: kernel references to them are
     positional, so swapping two names would otherwise go unnoticed while
     changing how every statement reads. *)
  Array.iter
    (fun (mip : one_inductive_body) ->
      add " (ind "; add (Id.to_string mip.mind_typename);
      (* Only primitive records differ for the kernel (eta, projections).
         Asked through Inductive so the same source builds on Rocq 9.1 and
         9.2, which keep the record field in different places. *)
      add (if Inductive.is_primitive_record (mib, mip) then " primrecord" else " norecord");
      add " "; canon deps buf mip.mind_user_arity;
      Array.iteri
        (fun j ty ->
          add " (ctor "; add (Id.to_string mip.mind_consnames.(j));
          add " "; canon deps buf ty; add ")")
        mip.mind_user_lc;
      add ")")
    mib.mind_packets;
  add ")";
  let deps = SSet.remove self !deps in
  let names =
    Array.to_list
      (Array.map (fun (mip : one_inductive_body) -> S (Id.to_string mip.mind_typename))
         mib.mind_packets)
  in
  let gr = GlobRef.IndRef (mind, 0) in
  (* Every type of the block and every constructor: all of them lead here. *)
  let printed =
    List.concat
      (List.mapi
         (fun i (mip : one_inductive_body) ->
           printed_of (GlobRef.IndRef (mind, i))
           @ List.concat
               (List.mapi
                  (fun j _ -> printed_of (GlobRef.ConstructRef ((mind, i), j + 1)))
                  (Array.to_list mip.mind_consnames)))
         (Array.to_list mib.mind_packets))
  in
  let node =
    O
      [ ("kind", S "inductive");
        ("name", S (name_of_mind mind));
        ("names", L names);
        ("library", S (library_of_modpath (modpath_of_mind mind)));
        ("arity", B true);
        ("type_canon", S (Buffer.contents buf));
        ("body_canon", Null);
        ("type_deps", sset_json deps);
        ("body_deps", L []);
        ("pretty_type", Null);
        ("pretty_full", S (pr_print env sigma gr));
        ("printed", L (List.map (fun n -> S n) printed));
        ("flags", L (List.map (fun f -> S f) (flag_issues mib.mind_typing_flags))) ]
  in
  (node, deps)

(* Worklist traversal: every global reachable from [start] through types and
   through the bodies the kernel can see. *)
let traverse env sigma nodes start =
  let todo = Queue.create () in
  SSet.iter (fun k -> Queue.add k todo) start;
  while not (Queue.is_empty todo) do
    let k = Queue.pop todo in
    if not (Hashtbl.mem nodes k) then begin
      let node, deps =
        match Hashtbl.find targets k with
        | TConst kn -> constant_node env sigma kn
        | TMind mind -> mind_node env sigma mind
      in
      Hashtbl.add nodes k node;
      SSet.iter (fun d -> Queue.add d todo) deps
    end
  done

(* ---------- assumptions of the proof ---------- *)

let assumptions_of env sigma gr =
  (* Exactly what [Print Assumptions] computes. *)
  let set = Compat.assumptions env [ gr ] in
  let extra = ref SSet.empty in
  let items =
    Printer.ContextObjectMap.fold
      (fun obj ty acc ->
        let item kind name key =
          O [ ("kind", S kind); ("name", S name); ("key", key);
              ("type", S (safe_pp (fun () -> Printer.pr_ltype_env env sigma ty))) ]
        in
        match obj with
        | Printer.Variable id -> item "section_variable" (Id.to_string id) Null :: acc
        | Printer.Axiom (Printer.Constant kn, _) ->
          let k = key_of_constant kn in
          if not (Hashtbl.mem targets k) then Hashtbl.add targets k (TConst kn);
          extra := SSet.add k !extra;
          item "axiom" (name_of_constant kn) (S k) :: acc
        | Printer.Axiom (Printer.Positive mind, _) ->
          item "positivity_assumed" (name_of_mind mind) Null :: acc
        | Printer.Axiom (Printer.Guarded gr, _) ->
          item "guardedness_assumed" (full_name gr) Null :: acc
        | Printer.Axiom (Printer.TypeInType gr, _) ->
          item "type_in_type" (full_name gr) Null :: acc
        | Printer.Axiom (Printer.UIP mind, _) ->
          item "definitional_uip" (name_of_mind mind) Null :: acc
        | Printer.Opaque _ | Printer.Transparent _ -> acc)
      set []
  in
  (List.rev items, !extra)

(* A constant without a body is not always an axiom: a field of a module
   sealed by a signature ([Module M : S := Impl]) has an implementation the
   kernel checked, it is just hidden. [Print Assumptions] sees through the
   seal, so ask it which of the body-less constants are real axioms and mark
   the others as "sealed". *)
let reclassify_sealed env nodes =
  let kind_of = function
    | O fields -> (match List.assoc_opt "kind" fields with Some (S k) -> k | _ -> "")
    | _ -> ""
  in
  let undef = Hashtbl.fold (fun k v acc -> if kind_of v = "axiom" then k :: acc else acc) nodes [] in
  if undef <> [] then begin
    let grs =
      List.filter_map
        (fun k ->
          match Hashtbl.find_opt targets k with
          | Some (TConst kn) -> Some (GlobRef.ConstRef kn)
          | _ -> None)
        undef
    in
    let set = Compat.assumptions env grs in
    let real =
      Printer.ContextObjectMap.fold
        (fun obj _ acc ->
          match obj with
          | Printer.Axiom (Printer.Constant kn, _) -> SSet.add (key_of_constant kn) acc
          | _ -> acc)
        set SSet.empty
    in
    List.iter
      (fun k ->
        if not (SSet.mem k real) then
          match Hashtbl.find nodes k with
          | O fields ->
            Hashtbl.replace nodes k
              (O (List.map (fun (n, v) -> if n = "kind" then (n, S "sealed") else (n, v)) fields))
          | _ -> ())
      undef
  end

(* ---------- the statement, taken apart ---------- *)

(* A statement the way a reader takes it apart: what it is about (the
   variables it quantifies over), what it assumes (its premises), and what it
   then claims. Each piece is printed by Rocq from the kernel term, in the
   context of the pieces before it, so together the pieces say exactly what
   the statement says: nothing is rephrased here. A piece is a premise when
   it is a proposition; anything else is something the statement is about.
   A claim that is a conjunction is given as its parts. *)
let parts env sigma ty =
  let proposition env t =
    try
      let q = Retyping.get_sort_quality_of env sigma (EConstr.of_constr t) in
      Some (UnivGen.QualityOrSet.is_prop q || UnivGen.QualityOrSet.is_sprop q)
    with e when CErrors.noncritical e -> None
  in
  let rec claims c =
    match Constr.kind c with
    | Constr.App (h, [| a; b |]) ->
      (match Constr.kind h with
       | Constr.Ind ((mind, _), _) when name_of_mind mind = "Corelib.Init.Logic.and" ->
         claims a @ claims b
       | _ -> [ c ])
    | _ -> [ c ]
  in
  let fresh na premise avoid =
    let base =
      match Context.binder_name na with
      | Names.Name id -> id
      | Names.Anonymous -> Names.Id.of_string (if premise then "H" else "x")
    in
    Namegen.next_ident_away base avoid
  in
  let rec go env avoid acc c =
    match Constr.kind c with
    | Constr.Prod (na, t, body) ->
      let premise =
        match proposition env t with Some p -> p | None -> Vars.noccurn 1 body
      in
      let id = fresh na premise avoid in
      let piece =
        O [ ("kind", S (if premise then "assuming" else "given"));
            ("name", S (Names.Id.to_string id));
            ("text", S (safe_pp (fun () -> Printer.pr_ltype_env env sigma t)));
            ("math", math_term env sigma t) ]
      in
      let decl =
        Context.Rel.Declaration.LocalAssum (Context.map_annot (fun _ -> Names.Name id) na, t)
      in
      go (Environ.push_rel decl env) (Names.Id.Set.add id avoid) (piece :: acc) body
    | Constr.LetIn (na, v, t, body) ->
      let id = fresh na false avoid in
      let piece =
        O [ ("kind", S "where");
            ("name", S (Names.Id.to_string id));
            ("text", S (safe_pp (fun () -> Printer.pr_lconstr_env env sigma v)));
            ("math", math_term env sigma v) ]
      in
      let decl =
        Context.Rel.Declaration.LocalDef (Context.map_annot (fun _ -> Names.Name id) na, v, t)
      in
      go (Environ.push_rel decl env) (Names.Id.Set.add id avoid) (piece :: acc) body
    | Constr.Cast (c, _, _) -> go env avoid acc c
    | _ ->
      O [ ("pieces", L (List.rev acc));
          ("then",
           L (List.map (fun c -> S (safe_pp (fun () -> Printer.pr_ltype_env env sigma c)))
                (claims c)));
          ("then_math", L (List.map (fun c -> math_term env sigma c) (claims c))) ]
  in
  go env Names.Id.Set.empty [] ty

(* ---------- entry point ---------- *)

let dump file (refs : Libnames.qualid list) =
  let env = Global.env () in
  let sigma = Evd.from_env env in
  let nodes : (string, json) Hashtbl.t = Hashtbl.create 997 in
  let root q =
    let gr =
      try Nametab.global q
      with Not_found | Nametab.GlobalizationError _ ->
        CErrors.user_err Pp.(str "rocq-pacta: unknown reference " ++ Libnames.pr_qualid q)
    in
    match gr with
    | GlobRef.ConstRef kn ->
      let cb = Global.lookup_constant kn in
      let st_canon, st_deps = canon_term cb.const_type in
      let assumptions, axiom_keys = assumptions_of env sigma gr in
      traverse env sigma nodes (SSet.union st_deps axiom_keys);
      let body_kind =
        match cb.const_body with
        | Undef _ -> "axiom"
        | Def _ -> "transparent"
        | OpaqueDef _ -> "opaque"
        | Primitive _ -> "primitive"
        | Symbol _ -> "symbol"
      in
      O
        [ ("request", S (Libnames.string_of_qualid q));
          ("key", S (key_of_constant kn));
          ("name", S (full_name gr));
          ("library", S (library_of_modpath (modpath_of_constant kn)));
          ("body_kind", S body_kind);
          ("statement",
           S (safe_pp (fun () -> Printer.pr_ltype_env env sigma cb.const_type)));
          ("statement_explicit",
           S (safe_pp (fun () ->
                  Compat.pr_explicit env sigma cb.const_type)));
          ("statement_canon", S st_canon);
          ("statement_deps", sset_json st_deps);
          ("parts", parts env sigma cb.const_type);
          ("assumptions", L assumptions);
          ("flags", L (List.map (fun f -> S f) (flag_issues cb.const_typing_flags))) ]
    | _ ->
      CErrors.user_err
        Pp.(str "rocq-pacta: " ++ Libnames.pr_qualid q
            ++ str " is not a constant (expected a theorem or definition)")
  in
  let roots = List.map root refs in
  reclassify_sealed env nodes;
  let node_list =
    Hashtbl.fold (fun k v acc -> (k, v) :: acc) nodes []
    |> List.sort (fun (a, _) (b, _) -> String.compare a b)
  in
  let doc =
    O
      [ ("format", S "rocq-pacta-dump/1");
        ("rocq_version", S Coq_config.version);
        ("roots", L roots);
        ("nodes", O node_list) ]
  in
  let buf = Buffer.create 65536 in
  write buf doc;
  let oc = open_out_bin file in
  Buffer.output_buffer oc buf;
  close_out oc

(* ---------- dependency graph, proofs included ---------- *)

(* [dump] follows statements only: that is what a reviewer trusts. Someone
   writing a proof asks a different question: what is this lemma for, i.e.
   which audited theorem needs it, and through which lemmas? That takes the
   dependencies of proof terms too, which is what [Print Assumptions] walks.
   Only objects of the project's own libraries are kept: nobody is asking what
   the standard library is for. *)
let graph file libraries (refs : Libnames.qualid list) =
  let wanted = List.filter (fun s -> s <> "") (String.split_on_char ',' libraries) in
  let under lib =
    List.exists
      (fun p ->
        lib = p
        || (String.length lib > String.length p
            && String.sub lib 0 (String.length p + 1) = p ^ "."))
      wanted
  in
  let describe = function
    | GlobRef.ConstRef kn ->
      Some (key_of_constant kn, name_of_constant kn,
            library_of_modpath (modpath_of_constant kn))
    | GlobRef.IndRef (mind, _) | GlobRef.ConstructRef ((mind, _), _) ->
      Some (key_of_mind mind, name_of_mind mind, library_of_modpath (modpath_of_mind mind))
    | GlobRef.VarRef _ -> None
  in
  let grs =
    List.map
      (fun q ->
        try Nametab.global q
        with Not_found | Nametab.GlobalizationError _ ->
          CErrors.user_err Pp.(str "rocq-pacta: unknown reference " ++ Libnames.pr_qualid q))
      refs
  in
  let deps = Compat.traverse (Global.env ()) grs in
  let nodes : (string, string * SSet.t) Hashtbl.t = Hashtbl.create 997 in
  GlobRef.Map_env.iter
    (fun gr contents ->
      match describe gr with
      | Some (key, name, lib) when under lib ->
        let uses =
          match contents with
          | None -> SSet.empty
          | Some set ->
            GlobRef.Set_env.fold
              (fun d acc ->
                match describe d with
                | Some (k, _, l) when under l && k <> key -> SSet.add k acc
                | _ -> acc)
              set SSet.empty
        in
        let before = try snd (Hashtbl.find nodes key) with Not_found -> SSet.empty in
        Hashtbl.replace nodes key (name, SSet.union before uses)
      | _ -> ())
    deps;
  let roots =
    List.filter_map (fun gr -> match describe gr with Some (k, _, _) -> Some (S k) | None -> None) grs
  in
  let node_list =
    Hashtbl.fold (fun k (name, uses) acc -> (k, O [ ("name", S name); ("uses", sset_json uses) ]) :: acc)
      nodes []
    |> List.sort (fun (a, _) (b, _) -> String.compare a b)
  in
  let buf = Buffer.create 65536 in
  write buf (O [ ("format", S "rocq-pacta-graph/1"); ("roots", L roots); ("nodes", O node_list) ]);
  let oc = open_out_bin file in
  Buffer.output_buffer oc buf;
  close_out oc

(* ---------- evidence: examples about the spec ---------- *)

(* The shape of a statement: how many variables it quantifies over, how many
   premises it has, and whether it says that something does NOT hold. *)
let shape ty =
  let rec go binders premises c =
    match Constr.kind c with
    | Constr.Prod (_, _, body) ->
      if Vars.noccurn 1 body then go binders (premises + 1) body
      else go (binders + 1) premises body
    | Constr.Cast (c, _, _) -> go binders premises c
    | Constr.LetIn (_, _, _, body) -> go binders premises body
    | _ -> (binders, premises, c)
  in
  let binders, premises, concl = go 0 0 ty in
  let head = match Constr.kind concl with Constr.App (h, _) -> h | _ -> concl in
  (* [refutation]: the statement ends in a literal [False], so its last
     premise is the claim being denied rather than a condition. *)
  let refutation =
    match Constr.kind head with
    | Constr.Ind ((mind, _), _) -> name_of_mind mind = "Corelib.Init.Logic.False"
    | _ -> false
  in
  let negative =
    refutation
    || (match Constr.kind head with
        | Constr.Const (kn, _) -> name_of_constant kn = "Corelib.Init.Logic.not"
        | _ -> false)
  in
  (binders, premises, negative, refutation)

(* Trust Evidence "out.json" "thm1,thm2" ex1 ex2 ...
   What each example says and what its proof rests on: the axioms it reaches,
   the kernel checks that were off on the way, and which of the audited
   theorems it applies. A name that does not resolve (an example inside a
   functor, say) is reported as not found instead of stopping the run. *)
let evidence file theorems (refs : Libnames.qualid list) =
  let env = Global.env () in
  let sigma = Evd.from_env env in
  let resolve q =
    try (match Nametab.global q with GlobRef.ConstRef kn -> Some kn | _ -> None)
    with e when CErrors.noncritical e -> None
  in
  let wanted = List.filter (fun s -> s <> "") (String.split_on_char ',' theorems) in
  let audited =
    List.filter_map
      (fun s -> Option.map (fun kn -> (s, kn)) (resolve (Libnames.qualid_of_string s)))
      wanted
  in
  let audited_keys = SSet.of_list (List.map (fun (_, kn) -> key_of_constant kn) audited) in
  let found = List.map (fun q -> (q, resolve q)) refs in
  let roots = List.filter_map (fun (_, k) -> Option.map (fun kn -> GlobRef.ConstRef kn) k) found in
  let deps = Compat.traverse env roots in
  let memo = ref GlobRef.Map_env.empty in
  let empty = (SSet.empty, SSet.empty, SSet.empty) in
  let rec marks gr =
    match GlobRef.Map_env.find_opt gr !memo with
    | Some m -> m
    | None ->
      memo := GlobRef.Map_env.add gr empty !memo;
      let contents = GlobRef.Map_env.find_opt gr deps in
      let own =
        match gr with
        | GlobRef.ConstRef kn ->
          let cb = Global.lookup_constant kn in
          let name = name_of_constant kn in
          let key = key_of_constant kn in
          ( (match contents with Some None -> SSet.singleton name | _ -> SSet.empty),
            SSet.of_list (List.map (fun f -> f ^ " in " ^ name) (flag_issues cb.const_typing_flags)),
            (if SSet.mem key audited_keys then SSet.singleton key else SSet.empty) )
        | GlobRef.IndRef (m, _) | GlobRef.ConstructRef ((m, _), _) ->
          let mib = Global.lookup_mind m in
          ( SSet.empty,
            SSet.of_list
              (List.map (fun f -> f ^ " in " ^ name_of_mind m) (flag_issues mib.mind_typing_flags)),
            SSet.empty )
        | GlobRef.VarRef id -> (SSet.singleton ("section variable " ^ Id.to_string id), SSet.empty, SSet.empty)
      in
      let total =
        match contents with
        | Some (Some set) ->
          GlobRef.Set_env.fold
            (fun d (a, f, u) ->
              let a', f', u' = marks d in
              (SSet.union a a', SSet.union f f', SSet.union u u'))
            set own
        | _ -> own
      in
      memo := GlobRef.Map_env.add gr total !memo;
      total
  in
  let example (q, resolved) =
    let request = Libnames.string_of_qualid q in
    match resolved with
    | None -> O [ ("request", S request); ("found", B false) ]
    | Some kn ->
      let cb = Global.lookup_constant kn in
      let key = key_of_constant kn in
      let canon_text, st_deps = canon_term cb.const_type in
      let binders, premises, negative, _ = shape cb.const_type in
      let axioms, flags, uses = marks (GlobRef.ConstRef kn) in
      let body_kind =
        match cb.const_body with
        | Undef _ -> "axiom"
        | Def _ -> "transparent"
        | OpaqueDef _ -> "opaque"
        | Primitive _ -> "primitive"
        | Symbol _ -> "symbol"
      in
      O
        [ ("request", S request);
          ("found", B true);
          ("key", S key);
          ("name", S (name_of_constant kn));
          ("library", S (library_of_modpath (modpath_of_constant kn)));
          ("proposition", B (is_proposition env kn));
          ("body_kind", S body_kind);
          ("statement", S (safe_pp (fun () -> Printer.pr_ltype_env env sigma cb.const_type)));
          ("statement_canon", S canon_text);
          ("statement_deps", sset_json st_deps);
          ("binders", N binders);
          ("premises", N premises);
          ("negative", B negative);
          ("uses", sset_json (SSet.remove key uses));
          ("axioms", sset_json axioms);
          ("flags", sset_json flags) ]
  in
  let theorem (request, kn) =
    let cb = Global.lookup_constant kn in
    let binders, premises, negative, refutation = shape cb.const_type in
    O
      [ ("request", S request);
        ("key", S (key_of_constant kn));
        ("binders", N binders);
        ("premises", N premises);
        ("negative", B negative);
        ("refutation", B refutation) ]
  in
  let buf = Buffer.create 65536 in
  write buf
    (O
       [ ("format", S "rocq-pacta-evidence/1");
         ("theorems", L (List.map theorem audited));
         ("examples", L (List.map example found)) ]);
  let oc = open_out_bin file in
  Buffer.output_buffer oc buf;
  close_out oc
