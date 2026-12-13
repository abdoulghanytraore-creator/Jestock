// Comportements des pages JeStock.
(function () {
  'use strict';

  const tous = (selecteur, racine = document) => Array.from(racine.querySelectorAll(selecteur));
  const un = (selecteur, racine = document) => racine.querySelector(selecteur);

  const lireDonnees = id => {
    const bloc = document.getElementById(id);
    return bloc ? JSON.parse(bloc.textContent) : [];
  };
  const produits = lireDonnees('donnees-produits');
  const matieres = lireDonnees('donnees-matieres');
  const commandes = lireDonnees('donnees-commandes');
  const parId = (liste, id) => liste.find(a => String(a.id) === String(id));

  const nombre = valeur => new Intl.NumberFormat('fr-FR', { maximumFractionDigits: 3 }).format(valeur);
  const formater = (valeur, devise) =>
    new Intl.NumberFormat('fr-FR', { maximumFractionDigits: 2 }).format(valeur) + ' ' + devise;
  const dateFr = iso => (iso ? new Date(iso + 'T00:00:00').toLocaleDateString('fr-FR', { day: 'numeric', month: 'short', year: 'numeric' }) : '—');
  const arrondi = n => Math.round(n * 1000) / 1000;

  // Construit un élément sans jamais interpréter les saisies comme du HTML
  function creer(balise, classe, contenu) {
    const element = document.createElement(balise);
    if (classe) element.className = classe;
    (Array.isArray(contenu) ? contenu : [contenu]).forEach(c => { if (c !== undefined && c !== null) element.append(c); });
    return element;
  }

  function options(select, liste, valeur) {
    select.replaceChildren(...liste.map(([v, texte]) => new Option(texte, v)));
    if (valeur !== undefined && valeur !== null) select.value = String(valeur);
  }

  // Ajoute à la liste une valeur ancienne qui n'y figure pas (unité ou catégorie libre)
  function choisir(select, valeur) {
    if (valeur && !tous('option', select).some(o => o.value === valeur)) select.add(new Option(valeur, valeur));
    select.value = valeur;
  }

  // Un bloc masqué ne doit ni bloquer l'envoi ni être transmis
  function montrer(bloc, visible) {
    bloc.classList.toggle('hidden', !visible);
    tous('input, select, textarea', bloc).forEach(c => { c.disabled = !visible; });
  }

  // --- Fenêtres modales ------------------------------------------------------
  function ouvrir(modale) {
    tous('.jestock-modal').forEach(m => { if (m !== modale) fermer(m); });
    modale.classList.remove('hidden');
    modale.classList.add('flex');
    document.body.classList.add('overflow-hidden');
  }

  function fermer(modale) {
    modale.classList.add('hidden');
    modale.classList.remove('flex');
    if (!un('.jestock-modal:not(.hidden)')) document.body.classList.remove('overflow-hidden');
  }

  const preparations = {};

  document.addEventListener('click', e => {
    const bouton = e.target.closest('[data-open-modal]');
    if (!bouton) return;
    const modale = document.getElementById(bouton.dataset.openModal);
    if (!modale) return;
    const preparer = preparations[modale.id];
    if (preparer) preparer(modale, bouton.dataset);
    ouvrir(modale);
  });

  tous('.jestock-modal').forEach(modale => {
    tous('[data-close-modal]', modale).forEach(b => b.addEventListener('click', () => fermer(modale)));
    // Un clic à côté ne ferme pas une saisie en cours
    modale.addEventListener('click', e => { if (e.target === modale && !modale.dataset.saisie) fermer(modale); });
    const formulaire = un('form[method="POST"]', modale);
    if (formulaire) formulaire.addEventListener('input', () => { modale.dataset.saisie = '1'; });
  });

  document.addEventListener('keydown', e => {
    if (e.key === 'Escape') tous('.jestock-modal:not(.hidden)').forEach(fermer);
  });

  function remiseAZero(modale, formulaire) {
    formulaire.reset();
    delete modale.dataset.saisie;
    const erreurs = un('[data-modal-error]', modale);
    erreurs.replaceChildren();
    erreurs.classList.add('hidden');
  }

  // --- Article : ajout et modification ---------------------------------------
  const formArticle = un('form[data-article]');

  function majTypeArticle() {
    const type = un('[name="type_stock"]:checked', formArticle).value;
    tous('[data-si-type]', formArticle).forEach(b => montrer(b, b.dataset.siType === type));
    un('[data-libelle-nom]', formArticle).textContent = type === 'matiere' ? 'Nom de la matière première *' : 'Nom du produit *';
    montrer(un('[data-si-paquet]', formArticle), type === 'matiere' && formArticle.elements.unite.value === 'paquet');
    formArticle.elements.quantite.step = type === 'matiere' ? '0.001' : '1';
    formArticle.elements.seuil_alerte.step = type === 'matiere' ? '0.001' : '1';
  }

  function ajouterMatiere(ligneRecette = {}) {
    un('[data-sans-matiere]', formArticle).classList.toggle('hidden', matieres.length > 0);
    if (!matieres.length) return;
    const ligne = un('[data-ligne-recette]', formArticle).content.firstElementChild.cloneNode(true);
    const choix = un('[name="matiere_id"]', ligne);
    const unite = un('[name="matiere_unite"]', ligne);
    options(choix, matieres.map(m => [m.id, `${m.nom} (${m.unite})`]), ligneRecette.matiere || matieres[0].id);
    const majUnites = valeur => {
      const matiere = parId(matieres, choix.value);
      options(unite, matiere.unites.map(u => [u, u]), valeur || matiere.unite);
    };
    majUnites(ligneRecette.unite);
    choix.addEventListener('change', () => majUnites());
    un('[name="matiere_qte"]', ligne).value = ligneRecette.quantite || '';
    un('[data-retirer-matiere]', ligne).addEventListener('click', () => ligne.remove());
    un('[data-recette]', formArticle).append(ligne);
  }

  function remplirArticle(type, article) {
    const modale = document.getElementById('modal-article');
    remiseAZero(modale, formArticle);
    un('[data-recette]', formArticle).replaceChildren();
    un('[data-sans-matiere]', formArticle).classList.add('hidden');
    const champs = formArticle.elements;
    tous('[name="type_stock"]', formArticle).forEach(r => {
      r.checked = r.value === type;
      r.disabled = Boolean(article) && r.value !== type; // le type d'un article existant ne change pas
    });
    champs.id.value = article ? article.id : '';
    un('h2', modale).textContent = article ? `Modifier ${article.nom}` : 'Ajouter un article';
    champs.unite.value = type === 'matiere' ? 'kg' : 'unité';
    champs.seuil_alerte.value = modale.dataset.seuil;
    champs.quantite_affichee.value = article ? article.quantite : 0;
    if (article) {
      ['nom', 'code', 'quantite', 'seuil_alerte', 'fournisseur_nom', 'contenu_paquet', 'unite_contenu',
        'prix_achat', 'prix_vente', 'prix_unitaire'].forEach(nom => {
        if (article[nom] !== undefined) champs[nom].value = article[nom];
      });
      choisir(un(`[data-si-type="${type}"] [name="categorie"]`, formArticle), article.categorie);
      choisir(champs.unite, article.unite);
    }
    majTypeArticle();
    if (article && type === 'produit') article.recette.forEach(ajouterMatiere);
  }

  if (formArticle) {
    preparations['modal-article'] = (_, d) => {
      const type = d.type || (un('[data-tab="matieres"].rubrique-active') ? 'matiere' : 'produit');
      remplirArticle(type, d.id ? parId(type === 'matiere' ? matieres : produits, d.id) : null);
    };
    formArticle.addEventListener('change', e => {
      if (e.target.name === 'type_stock' || e.target.name === 'unite') majTypeArticle();
    });
    un('[data-ajouter-matiere]', formArticle).addEventListener('click', () => ajouterMatiere());
  }

  // --- Approvisionnement : fabrication ou achat -------------------------------
  const formAppro = un('form[data-appro]');

  function etatAppro() {
    const type = un('[name="type_stock"]:checked', formAppro).value;
    const liste = type === 'matiere' ? matieres : produits;
    const article = parId(liste, formAppro.elements[type === 'matiere' ? 'matiere' : 'produit'].value);
    return { type, article, fabrication: type === 'produit' && article && article.recette.length > 0 };
  }

  function reprendreValeurs() {
    const { type, article } = etatAppro();
    if (!article) return;
    formAppro.elements[type === 'matiere' ? 'prix_unitaire' : 'prix_achat'].value =
      type === 'matiere' ? article.prix_unitaire : article.prix_achat;
    formAppro.elements.fournisseur_nom.value = article.fournisseur_nom;
  }

  function majAppro() {
    const { type, article, fabrication } = etatAppro();
    const achat = type === 'matiere';
    const modale = formAppro.closest('.jestock-modal');
    tous('[data-si-type]', formAppro).forEach(b => montrer(b, b.dataset.siType === type));
    montrer(un('[data-si-achat]', formAppro), !achat && !fabrication);
    tous('[data-si-fournisseur]', formAppro).forEach(b => montrer(b, !fabrication));
    montrer(un('[data-consommation]', formAppro), Boolean(fabrication));
    formAppro.elements.fournisseur_nom.required = achat;
    formAppro.elements.quantite.step = achat ? '0.001' : '1';
    formAppro.elements.quantite.min = achat ? '0.001' : '1';
    un('[data-libelle-quantite]', formAppro).textContent =
      achat ? 'Quantité achetée *' : fabrication ? 'Quantité à fabriquer *' : 'Quantité à ajouter *';
    un('[data-libelle-date]', formAppro).textContent = fabrication ? 'Date de fabrication *' : "Date d'approvisionnement *";
    un('[data-libelle-fournisseur]', formAppro).textContent = achat ? 'Nom du fournisseur *' : 'Nom du fournisseur';
    un('[data-libelle-resultat]', formAppro).textContent = fabrication ? 'Statut fabrication' : 'Montant total';

    const ajout = Math.max(0, Number(formAppro.elements.quantite.value) || 0);
    un('[data-apercu-actuel]', formAppro).textContent = article ? `${nombre(article.quantite)} ${article.unite}` : '—';
    un('[data-apercu-nouveau]', formAppro).textContent = article ? `${nombre(arrondi(article.quantite + ajout))} ${article.unite}` : '—';

    const resultat = un('[data-apercu-resultat]', formAppro);
    let manque = false;
    if (fabrication) {
      const lignes = article.recette.map(l => {
        const matiere = parId(matieres, l.matiere);
        const besoin = arrondi(convertir(l.quantite * ajout, l.unite, matiere));
        const suffit = besoin <= matiere.quantite;
        manque = manque || !suffit;
        return creer('tr', 'border-b border-outline-variant', [
          creer('td', 'py-1.5 font-label text-label-md', matiere.nom),
          creer('td', 'py-1.5 text-right tabular-nums', `${nombre(arrondi(l.quantite * ajout))} ${l.unite}`),
          creer('td', 'py-1.5 text-right tabular-nums text-on-surface-variant', `${nombre(matiere.quantite)} ${matiere.unite}`),
          creer('td', 'py-1.5 text-right font-label text-label-md ' + (suffit ? 'text-success' : 'text-danger'),
            suffit ? 'Suffisant' : `Manque ${nombre(arrondi(besoin - matiere.quantite))} ${matiere.unite}`),
        ]);
      });
      const entete = creer('tr', 'border-b border-outline-variant text-on-surface-variant', [
        creer('th', 'py-1 text-left', 'Matière'), creer('th', 'py-1 text-right', 'Nécessaire'),
        creer('th', 'py-1 text-right', 'Disponible'), creer('th', 'py-1 text-right', 'Statut'),
      ]);
      un('[data-consommation-contenu]', formAppro).replaceChildren(
        creer('table', 'w-full text-body-md', [creer('thead', '', entete), creer('tbody', '', lignes)]),
      );
      resultat.textContent = manque ? 'Stock insuffisant' : 'Prêt';
    } else {
      const prix = Number(formAppro.elements[achat ? 'prix_unitaire' : 'prix_achat'].value) || 0;
      resultat.textContent = formater(ajout * prix, modale.dataset.devise);
    }
    resultat.classList.toggle('text-danger', manque);
    un('button[type="submit"]', formAppro).disabled = manque;
  }

  // Quantité d'une ligne de recette exprimée dans l'unité de stock de la matière
  function convertir(quantite, unite, matiere) {
    const facteurs = { 'g>kg': 0.001, 'kg>g': 1000, 'ml>L': 0.001, 'L>ml': 1000 };
    if (unite === matiere.unite) return quantite;
    if (facteurs[`${unite}>${matiere.unite}`]) return quantite * facteurs[`${unite}>${matiere.unite}`];
    if (matiere.unite === 'paquet' && matiere.contenu_paquet) {
      const contenu = matiere.unite_contenu || 'unité';
      return convertir(quantite, unite, { unite: contenu }) / matiere.contenu_paquet;
    }
    return quantite;
  }

  if (formAppro) {
    preparations['modal-restock'] = (modale, d) => {
      remiseAZero(modale, formAppro);
      const type = d.type || (un('[data-tab="matieres"].rubrique-active') ? 'matiere' : 'produit');
      tous('[name="type_stock"]', formAppro).forEach(r => { r.checked = r.value === type; });
      options(formAppro.elements.produit, produits.map(p => [p.id, `${p.nom} (stock : ${nombre(p.quantite)} ${p.unite})`]));
      options(formAppro.elements.matiere, matieres.map(m => [m.id, `${m.nom} (stock : ${nombre(m.quantite)} ${m.unite})`]));
      if (d.id) formAppro.elements[type === 'matiere' ? 'matiere' : 'produit'].value = d.id;
      reprendreValeurs();
      if (d.fournisseur) formAppro.elements.fournisseur_nom.value = d.fournisseur;
      majAppro();
    };
    formAppro.addEventListener('change', e => {
      if (['type_stock', 'produit', 'matiere'].includes(e.target.name)) reprendreValeurs();
      majAppro();
    });
    formAppro.addEventListener('input', majAppro);
  }

  // --- Commande : ajout et modification ---------------------------------------
  const formCommande = un('form[data-commande]');

  // Stock disponible : ce qui reste, plus ce que la commande modifiée avait déjà réservé
  function disponible(produit) {
    const commande = parId(commandes, formCommande.elements.id.value);
    const reserve = commande
      ? commande.lignes.filter(l => l.produit === produit.id).reduce((s, l) => s + l.quantite, 0) : 0;
    return produit.quantite + reserve;
  }

  function majTotal() {
    const devise = formCommande.closest('.jestock-modal').dataset.devise;
    const demandes = {};
    let total = 0;
    tous('.ligne-commande', formCommande).forEach(ligne => {
      const produit = parId(produits, un('[name="produit_id"]', ligne).value);
      const quantite = Number(un('[name="quantite"]', ligne).value) || 0;
      const sousTotal = quantite * (Number(un('[name="prix"]', ligne).value) || 0);
      total += sousTotal;
      un('[data-sous-total]', ligne).textContent = formater(sousTotal, devise);
      un('[data-stock]', ligne).textContent = produit ? `Stock dispo : ${disponible(produit)} ${produit.unite}` : '';
      if (produit) demandes[produit.id] = (demandes[produit.id] || 0) + quantite;
    });
    const commande = parId(commandes, formCommande.elements.id.value);
    if (commande) total += commande.lignes.filter(l => !l.produit).reduce((s, l) => s + l.quantite * l.prix, 0);
    const depasse = Object.entries(demandes).some(([id, q]) => q > disponible(parId(produits, id)));
    un('[data-alerte-stock]', formCommande).classList.toggle('hidden', !depasse);
    un('button[type="submit"]', formCommande).disabled = depasse;
    un('[data-total]', formCommande).textContent = formater(total, devise);
  }

  function ajouterLigne(valeurs = {}) {
    const ligne = un('[data-ligne-commande]', formCommande).content.firstElementChild.cloneNode(true);
    const choix = un('[name="produit_id"]', ligne);
    const prix = un('[name="prix"]', ligne);
    options(choix, [['', 'Choisir un produit'], ...produits.map(p => [p.id, p.nom])], valeurs.produit || '');
    un('[name="quantite"]', ligne).value = valeurs.quantite || 1;
    prix.value = valeurs.prix ?? '';
    choix.addEventListener('change', () => {
      const produit = parId(produits, choix.value);
      prix.value = produit ? produit.prix_vente : '';
    });
    un('[data-retirer-ligne]', ligne).addEventListener('click', () => {
      if (tous('.ligne-commande', formCommande).length > 1) ligne.remove();
      majTotal();
    });
    un('[data-lignes]', formCommande).append(ligne);
  }

  function remplirCommande(commande) {
    const modale = formCommande.closest('.jestock-modal');
    remiseAZero(modale, formCommande);
    un('[data-lignes]', formCommande).replaceChildren();
    const champs = formCommande.elements;
    champs.id.value = commande ? commande.id : '';
    un('h2', modale).textContent = commande ? `Modifier la commande ${commande.reference}` : 'Nouvelle commande';
    if (commande) {
      champs.nom_client.value = commande.client;
      champs.date_commande.value = commande.date;
      champs.statut_paiement.value = commande.statut;
      champs.mode_paiement.value = commande.mode;
      commande.lignes.filter(l => l.produit).forEach(ajouterLigne);
    }
    if (!un('.ligne-commande', formCommande)) ajouterLigne();
    majTotal();
  }

  if (formCommande) {
    preparations['modal-new-order'] = (_, d) => remplirCommande(d.id ? parId(commandes, d.id) : null);
    un('[data-ajouter-ligne]', formCommande).addEventListener('click', () => { ajouterLigne(); majTotal(); });
    formCommande.addEventListener('input', majTotal);
    formCommande.addEventListener('change', majTotal);
  }

  // --- Détails et livraison d'une commande ------------------------------------
  let commandeAffichee = null;

  preparations['modal-details'] = (modale, d) => {
    const c = commandeAffichee = parId(commandes, d.id);
    const devise = modale.dataset.devise;
    const info = (titre, valeur) => creer('div', '', [
      creer('p', 'font-body text-label-md text-on-surface-variant', titre), creer('p', 'font-label text-label-lg', valeur),
    ]);
    const colonne = (balise, classe, texte) => creer(balise, `py-2 ${classe}`, texte);
    const lignes = c.lignes.map(l => creer('tr', 'border-b border-outline-variant', [
      colonne('td', 'font-label text-label-md', l.nom), colonne('td', 'text-center tabular-nums', String(l.quantite)),
      colonne('td', 'text-right tabular-nums', formater(l.prix, devise)),
      colonne('td', 'text-right font-label text-label-md tabular-nums', formater(l.quantite * l.prix, devise)),
    ]));
    un('[data-details]', modale).replaceChildren(
      creer('p', 'font-mono text-mono-sm text-on-surface-variant', `${c.reference} · ${c.client}`),
      creer('div', 'grid grid-cols-2 sm:grid-cols-3 gap-gutter-md bg-surface-container-low border border-outline-variant rounded p-gutter-md', [
        info('Client', c.client), info('Date de commande', dateFr(c.date)),
        info('Statut paiement', c.statut === 'payee' ? 'Payée' : 'En avoir'), info('Mode de paiement', c.mode_libelle || '—'),
        info('Livraison', c.livree ? `Livrée (${dateFr(c.date_livraison)})` : 'Non livrée'),
      ]),
      creer('table', 'w-full text-left', [
        creer('thead', '', creer('tr', 'border-b border-outline-variant text-on-surface-variant font-label text-label-md', [
          colonne('th', '', 'Produit'), colonne('th', 'text-center', 'Qté'),
          colonne('th', 'text-right', 'Prix unit.'), colonne('th', 'text-right', 'Sous-total'),
        ])),
        creer('tbody', '', lignes),
      ]),
      creer('div', 'flex items-center justify-between', [
        creer('span', 'font-label text-label-lg', 'Montant total'),
        creer('span', 'font-headline text-headline-md text-primary tabular-nums', formater(c.total, devise)),
      ]),
    );
  };

  const formLivraison = un('form[data-livraison]');

  function majLivraison() {
    montrer(un('[data-si-livree]', formLivraison), formLivraison.elements.statut.value === 'livree');
  }

  if (formLivraison) {
    const modele = formLivraison.getAttribute('action');
    preparations['modal-livraison'] = (_, d) => {
      const c = parId(commandes, d.id);
      formLivraison.reset();
      formLivraison.setAttribute('action', modele.replace('/0/', `/${c.id}/`));
      un('[data-livraison-commande]', formLivraison).textContent = `Commande ${c.reference} — ${c.client}`;
      if (c.date_livraison) formLivraison.elements.date_livraison.value = c.date_livraison;
      majLivraison();
    };
    formLivraison.addEventListener('change', majLivraison);
  }

  // --- Aperçus : facture, relevé, rapports ------------------------------------
  function majApercu(modale) {
    const choix = un('[data-apercu-choix]', modale);
    const periode = choix.elements.periode;
    const perso = un('[data-si-custom]', choix);
    if (perso) montrer(perso, periode && periode.value === 'custom');

    let nom = modale.dataset.nom;
    if (choix.elements.genre) {
      const general = choix.elements.genre.value === 'general';
      montrer(un('[data-si-individuel]', choix), !general);
      nom = general ? 'general' : choix.elements.rapport.value;
    }
    const parametres = new URLSearchParams(new FormData(choix));
    parametres.delete('genre');
    parametres.delete('rapport');
    const adresse = format => `${modale.dataset.base.replace('NOM', nom).replace('FORMAT', format)}?${parametres}`;

    const corps = un('[data-apercu-corps]', modale);
    tous('[data-telecharger]', modale).forEach(lien => { lien.href = adresse(lien.dataset.telecharger); });
    const demande = modale.demande = adresse('html');
    fetch(demande)
      .then(r => {
        if (!r.ok || r.redirected) throw new Error();
        return r.text();
      })
      .then(html => { if (modale.demande === demande) corps.innerHTML = html; }) // HTML produit et échappé par le serveur
      .catch(() => {
        if (modale.demande === demande) {
          corps.replaceChildren(creer('p', 'text-center text-on-surface-variant py-8', 'Aperçu indisponible. Rechargez la page.'));
        }
      });
  }

  tous('[data-apercu]').forEach(modale => {
    const choix = un('[data-apercu-choix]', modale);
    choix.addEventListener('change', () => majApercu(modale));
    const recherche = un('[data-chercher-client]', choix);
    if (recherche) {
      const select = choix.elements.client;
      const tousLesClients = tous('option', select).map(o => [o.value, o.textContent]);
      recherche.addEventListener('input', () => {
        const texte = normaliser(recherche.value.trim());
        const trouves = tousLesClients.filter(([, nom]) => normaliser(nom).includes(texte));
        options(select, trouves.length ? trouves : [['', 'Aucun client trouvé']]);
        majApercu(modale);
      });
    }
    un('[data-imprimer]', modale).addEventListener('click', () => {
      const zone = document.getElementById('zone-impression');
      zone.replaceChildren(...Array.from(un('[data-apercu-corps]', modale).children, e => e.cloneNode(true)));
      document.body.classList.add('impression');
      window.print();
    });
    preparations[modale.id] = preparations[modale.id] || (() => majApercu(modale));
  });
  window.addEventListener('afterprint', () => document.body.classList.remove('impression'));

  function voirDocument(idModale, champ, valeur) {
    const modale = document.getElementById(idModale);
    const choix = un('[data-apercu-choix]', modale);
    if (champ) choix.elements[champ].value = valeur;
    ouvrir(modale);
    majApercu(modale);
  }

  const facture = un('[data-voir-facture]');
  if (facture) {
    facture.addEventListener('click', () => voirDocument('modal-facture', 'commande', commandeAffichee.id));
    un('[data-voir-releve]').addEventListener('click', () => voirDocument('modal-releve', 'client', commandeAffichee.client_id));
  }

  // --- Onglets de la gestion du stock -----------------------------------------
  const zoneOnglets = un('[data-onglets]');

  function activerOnglet(nom) {
    tous('[data-tab]', zoneOnglets).forEach(b => b.classList.toggle('rubrique-active', b.dataset.tab === nom));
    tous('[data-panneau]', zoneOnglets).forEach(p => p.classList.toggle('hidden', p.dataset.panneau !== nom));
    history.replaceState(null, '', `?onglet=${nom}`);
    // Après un enregistrement, on revient sur le même onglet
    tous('input[name="next"]').forEach(c => { c.value = `${location.pathname}?onglet=${nom}`; });
  }

  if (zoneOnglets) {
    tous('[data-tab]', zoneOnglets).forEach(b => b.addEventListener('click', () => activerOnglet(b.dataset.tab)));
    activerOnglet(zoneOnglets.dataset.onglets);
    tous('[data-voir-alertes]').forEach(b => b.addEventListener('click', () => {
      activerOnglet(b.dataset.voirAlertes);
      const statut = un(`[data-panneau="${b.dataset.voirAlertes}"] [data-filtre="statut"]`);
      statut.value = 'alerte';
      statut.dispatchEvent(new Event('change'));
    }));
  }

  // --- Inventaire : écarts ----------------------------------------------------
  const formInventaire = un('form[data-inventaire]');

  function majEcart(champ) {
    const cellule = un('[data-ecart]', champ.closest('tr'));
    const ecart = arrondi(Number(champ.value) - Number(champ.dataset.theorique));
    cellule.textContent = champ.value === '' ? '—' : `${ecart > 0 ? '+' : ''}${nombre(ecart)} ${champ.dataset.unite}`;
    cellule.classList.toggle('text-danger', ecart < 0);
    cellule.classList.toggle('text-success', ecart > 0);
    cellule.classList.toggle('text-on-surface-variant', !ecart);
  }

  if (formInventaire) {
    formInventaire.addEventListener('input', e => { if (e.target.dataset.theorique !== undefined) majEcart(e.target); });
    formInventaire.addEventListener('reset', () => setTimeout(() => tous('[data-theorique]', formInventaire).forEach(majEcart)));
  }

  // --- Réaffichage d'une saisie refusée ---------------------------------------
  const etatBrut = document.getElementById('etat-formulaire');
  if (etatBrut) {
    const etat = JSON.parse(etatBrut.textContent);
    const modale = document.getElementById(etat.modale);
    if (modale) {
      const formulaire = un('form[method="POST"]', modale);
      const d = etat.donnees;
      const premier = nom => (d[nom] || [''])[0];
      if (formulaire === formArticle) {
        const type = premier('type_stock') || 'produit';
        remplirArticle(type, parId(type === 'matiere' ? matieres : produits, premier('id')) || null);
        un('[data-recette]', formArticle).replaceChildren();
        (d.matiere_id || []).forEach((matiere, i) => ajouterMatiere({ matiere, quantite: d.matiere_qte[i], unite: d.matiere_unite[i] }));
      } else if (formulaire === formCommande) {
        remplirCommande(parId(commandes, premier('id')) || null);
        un('[data-lignes]', formCommande).replaceChildren();
        (d.produit_id || []).forEach((produit, i) => ajouterLigne({ produit, quantite: d.quantite[i], prix: d.prix[i] }));
      } else if (formulaire === formAppro) {
        preparations['modal-restock'](modale, { type: premier('type_stock'), id: premier(premier('type_stock')) });
      }
      // Valeurs des champs simples (les lignes répétées sont déjà remplies)
      Object.entries(d).forEach(([nom, valeurs]) => {
        if (['produit_id', 'matiere_id', 'matiere_qte', 'matiere_unite', 'prix'].includes(nom)) return;
        if (formulaire === formCommande && nom === 'quantite') return;
        tous(`[name="${CSS.escape(nom)}"]`, formulaire).forEach(champ => {
          if (champ.type === 'radio') champ.checked = valeurs.includes(champ.value);
          else if (champ.type !== 'hidden' && !champ.disabled) champ.value = valeurs[0];
        });
      });
      if (formulaire === formArticle) majTypeArticle();
      if (formulaire === formAppro) majAppro();
      if (formulaire === formCommande) majTotal();
      const erreurs = un('[data-modal-error]', modale);
      etat.erreurs.forEach(texte => erreurs.append(creer('p', '', texte)));
      erreurs.classList.remove('hidden');
      ouvrir(modale);
    }
  }

  // --- Envoi des formulaires : confirmation et anti double-clic ----------------
  tous('form[method="POST"]').forEach(formulaire => {
    formulaire.addEventListener('submit', e => {
      if (formulaire.dataset.confirm && !window.confirm(formulaire.dataset.confirm)) {
        e.preventDefault();
        return;
      }
      if (formulaire.dataset.envoye) {
        e.preventDefault();
        return;
      }
      formulaire.dataset.envoye = '1';
    });
  });
  // Retour arrière du navigateur : la page restaurée doit pouvoir renvoyer
  window.addEventListener('pageshow', () => tous('form').forEach(f => delete f.dataset.envoye));

  tous('[data-envoi-auto]').forEach(champ => champ.addEventListener('change', () => champ.form.submit()));

  // --- Recherche et filtres des tableaux ---------------------------------------
  function normaliser(texte) {
    return texte.normalize('NFD').replace(/[̀-ͯ]/g, '').toLowerCase();
  }

  tous('[data-filtrable]').forEach(zone => {
    const lignes = tous('[data-ligne]', zone);
    const controles = tous('[data-filtre]', zone);
    const onglets = tous('[data-onglet]', zone);
    const aucun = un('[data-aucun-resultat]', zone);

    function filtrer() {
      let visibles = 0;
      const actif = onglets.find(o => o.classList.contains('onglet-actif'));
      lignes.forEach(ligne => {
        let visible = controles.every(c => {
          const cle = c.dataset.filtre;
          if (cle === 'texte') return normaliser(ligne.dataset.texte || ligne.textContent).includes(normaliser(c.value.trim()));
          if (c.value === 'all') return true;
          if (c.hasAttribute('data-contient')) return ligne.dataset[cle].includes(c.value);
          if (c.value === 'alerte') return ligne.dataset[cle] !== 'En stock';
          return ligne.dataset[cle] === c.value;
        });
        if (actif && actif.dataset.valeur !== 'all') {
          visible = visible && ligne.dataset[actif.dataset.onglet] === actif.dataset.valeur;
        }
        ligne.classList.toggle('hidden', !visible);
        if (visible) visibles += 1;
      });
      if (aucun) aucun.classList.toggle('hidden', visibles > 0 || lignes.length === 0);
    }

    controles.forEach(c => c.addEventListener(c.tagName === 'SELECT' ? 'change' : 'input', filtrer));
    onglets.forEach(onglet => onglet.addEventListener('click', () => {
      onglets.forEach(o => o.classList.toggle('onglet-actif', o === onglet));
      filtrer();
    }));
  });

  // --- Pagination des indicateurs de l'accueil ---------------------------------
  tous('[data-kpi]').forEach(zone => {
    const boutons = tous('[data-kpi-aller]', zone);
    boutons.forEach(bouton => bouton.addEventListener('click', () => {
      const page = bouton.dataset.kpiAller;
      tous('[data-kpi-page]', zone).forEach(p => {
        const visible = p.dataset.kpiPage === page;
        p.classList.toggle('hidden', !visible);
        p.classList.toggle('grid', visible);
      });
      boutons.forEach(b => {
        b.classList.toggle('onglet-actif', b === bouton);
        b.setAttribute('aria-current', b === bouton ? 'page' : 'false');
      });
      un('[data-kpi-statut]', zone).textContent =
        page === '1' ? 'Indicateurs 1–3 sur 6 · Page 1 sur 2' : 'Indicateurs 4–6 sur 6 · Page 2 sur 2';
    }));
  });

  // --- Afficher / masquer le mot de passe --------------------------------------
  tous('[data-voir-mot-de-passe]').forEach(bouton => bouton.addEventListener('click', () => {
    const champ = document.getElementById(bouton.dataset.voirMotDePasse);
    const masque = champ.type === 'password';
    champ.type = masque ? 'text' : 'password';
    un('span', bouton).textContent = masque ? 'visibility_off' : 'visibility';
  }));
})();
