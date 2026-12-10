// Comportements communs aux pages JeStock.
(function () {
  'use strict';

  const tous = (selecteur, racine = document) => Array.from(racine.querySelectorAll(selecteur));

  function formater(valeur, devise) {
    return new Intl.NumberFormat('fr-FR', { maximumFractionDigits: 2 }).format(valeur) + ' ' + devise;
  }

  // --- Fenêtres modales ------------------------------------------------------
  function afficher(element, visible, mode = 'flex') {
    element.classList.toggle('hidden', !visible);
    element.classList.toggle(mode, visible);
  }

  function ouvrir(modale) {
    afficher(modale, true);
    document.body.classList.add('overflow-hidden');
    majChampsVisibles(modale);
    majApprovisionnement(modale);
    majTotal(modale);
  }

  // --- Champs qui dépendent d'un autre choix ---------------------------------
  function basculer(racine, selecteur, visible) {
    tous(selecteur, racine).forEach(bloc => {
      bloc.classList.toggle('hidden', !visible);
      // Un champ masqué ne doit ni bloquer l'envoi ni être transmis
      tous('input, select, textarea', bloc).forEach(c => { c.disabled = !visible; });
    });
  }

  function majChampsVisibles(racine) {
    tous('select[name="type_produit"]', racine).forEach(choix => {
      basculer(choix.closest('form'), '[data-si-revente]', choix.value !== 'fabrique');
    });
    tous('input[name="statut_paiement"]:checked', racine).forEach(choix => {
      basculer(choix.closest('form'), '[data-si-paye]', choix.value === 'payee');
    });
  }

  document.addEventListener('change', e => {
    if (e.target.matches('[name="type_produit"], [name="statut_paiement"]')) {
      majChampsVisibles(e.target.closest('form'));
    }
  });
  majChampsVisibles(document);

  function fermer(modale) {
    afficher(modale, false);
    document.body.classList.remove('overflow-hidden');
  }

  tous('[data-open-modal]').forEach(bouton => {
    bouton.addEventListener('click', () => {
      const modale = document.getElementById(bouton.dataset.openModal);
      if (!modale) return;
      const produit = modale.querySelector('[data-appro="produit"]');
      if (produit && bouton.dataset.produit) {
        produit.value = bouton.dataset.produit;
        reprendrePrix(modale);
      }
      const fournisseur = modale.querySelector('[name="fournisseur_nom"]');
      if (fournisseur && bouton.dataset.fournisseur) fournisseur.value = bouton.dataset.fournisseur;
      const ingredient = modale.querySelector('select[name="ingredient"]');
      if (ingredient && bouton.dataset.ingredient) ingredient.value = bouton.dataset.ingredient;
      ouvrir(modale);
    });
  });

  tous('.jestock-modal').forEach(modale => {
    tous('[data-close-modal]', modale).forEach(b => b.addEventListener('click', () => fermer(modale)));
    modale.addEventListener('click', e => { if (e.target === modale) fermer(modale); });
  });

  document.addEventListener('keydown', e => {
    if (e.key !== 'Escape') return;
    tous('.jestock-modal').filter(m => !m.classList.contains('hidden')).forEach(fermer);
  });

  // --- Approvisionnement : aperçu -------------------------------------------
  function optionChoisie(select) {
    return select && select.value ? select.options[select.selectedIndex] : null;
  }

  function reprendrePrix(modale) {
    const option = optionChoisie(modale.querySelector('[data-appro="produit"]'));
    if (option) modale.querySelector('[data-appro="prix"]').value = option.dataset.buyPrice;
  }

  function majApprovisionnement(modale) {
    const select = modale.querySelector('[data-appro="produit"]');
    if (!select) return;
    const option = optionChoisie(select);
    const ecrire = (cle, texte) => { modale.querySelector(`[data-appro="${cle}"]`).textContent = texte; };
    const ajout = Number(modale.querySelector('[data-appro="quantite"]').value) || 0;
    const prix = Number(modale.querySelector('[data-appro="prix"]').value) || 0;
    const stock = option ? Number(option.dataset.stock) : null;
    ecrire('actuel', option ? `${stock} ${option.dataset.unit}` : '—');
    ecrire('nouveau', option ? `${stock + ajout} ${option.dataset.unit}` : '—');
    ecrire('total', formater(ajout * prix, modale.dataset.devise));
  }

  tous('[data-appro="produit"]').forEach(select => {
    const modale = select.closest('.jestock-modal');
    select.addEventListener('change', () => { reprendrePrix(modale); majApprovisionnement(modale); });
    tous('[data-appro="quantite"], [data-appro="prix"]', modale)
      .forEach(champ => champ.addEventListener('input', () => majApprovisionnement(modale)));
  });

  // --- Commande : lignes et total -------------------------------------------
  function majTotal(modale) {
    const sortie = modale.querySelector('[data-total]');
    if (!sortie) return;
    let total = 0;
    tous('.ligne-commande', modale).forEach(ligne => {
      const select = ligne.querySelector('select');
      const champ = ligne.querySelector('input[name="quantite"]');
      const option = optionChoisie(select);
      // Un produit fabriqué n'a pas de stock : seuls les ingrédients le limitent
      if (option && option.dataset.stock !== undefined) {
        champ.max = option.dataset.stock;
      } else {
        champ.removeAttribute('max');
      }
      if (option) total += Number(option.dataset.price) * (Number(champ.value) || 0);
    });
    sortie.textContent = formater(total, modale.dataset.devise);
  }

  function ajouterLigne(formulaire) {
    const conteneur = formulaire.querySelector('[data-lignes]');
    const ligne = conteneur.querySelector('.ligne-commande').cloneNode(true);
    ligne.querySelector('select').value = '';
    const quantite = ligne.querySelector('input');
    quantite.value = '1';
    quantite.removeAttribute('max');
    conteneur.appendChild(ligne);
    return ligne;
  }

  tous('form[data-commande]').forEach(formulaire => {
    const modale = formulaire.closest('.jestock-modal');
    formulaire.querySelector('[data-ajouter-ligne]').addEventListener('click', () => ajouterLigne(formulaire));
    formulaire.addEventListener('click', e => {
      const bouton = e.target.closest('[data-retirer-ligne]');
      if (!bouton) return;
      const lignes = tous('.ligne-commande', formulaire);
      const ligne = bouton.closest('.ligne-commande');
      if (lignes.length > 1) {
        ligne.remove();
      } else {
        ligne.querySelector('select').value = '';
        ligne.querySelector('input').value = '1';
      }
      majTotal(modale);
    });
    formulaire.addEventListener('input', () => majTotal(modale));
    formulaire.addEventListener('change', () => majTotal(modale));
  });

  // --- Réaffichage d'une saisie refusée --------------------------------------
  const etatBrut = document.getElementById('etat-formulaire');
  if (etatBrut) {
    const etat = JSON.parse(etatBrut.textContent);
    const modale = document.getElementById(etat.modale);
    if (modale) {
      const formulaire = modale.querySelector('form');
      if (formulaire.matches('[data-commande]')) {
        const attendu = (etat.donnees.produit_id || []).length;
        while (tous('.ligne-commande', formulaire).length < attendu) ajouterLigne(formulaire);
      }
      tous('input[type="checkbox"]', formulaire).forEach(c => { c.checked = c.name in etat.donnees; });
      Object.entries(etat.donnees).forEach(([nom, valeurs]) => {
        tous(`[name="${CSS.escape(nom)}"]`, formulaire).forEach((champ, i) => {
          if (champ.type === 'radio') champ.checked = valeurs.includes(champ.value);
          else if (champ.type !== 'checkbox' && champ.type !== 'hidden' && valeurs[i] !== undefined) champ.value = valeurs[i];
        });
      });
      const erreurs = modale.querySelector('[data-modal-error]');
      etat.erreurs.forEach(texte => {
        const ligne = document.createElement('p');
        ligne.textContent = texte;
        erreurs.appendChild(ligne);
      });
      erreurs.classList.remove('hidden');
      ouvrir(modale);
    }
  }

  // --- Envoi des formulaires : confirmation et anti double-clic --------------
  tous('form').forEach(formulaire => {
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

  // --- Recherche et filtres des tableaux -------------------------------------
  const normaliser = texte => texte.normalize('NFD').replace(/[̀-ͯ]/g, '').toLowerCase();

  tous('[data-filtrable]').forEach(zone => {
    const lignes = tous('[data-ligne]', zone);
    const controles = tous('[data-filtre]', zone);
    const onglets = tous('[data-onglet]', zone);
    const aucun = zone.querySelector('[data-aucun-resultat]');

    function filtrer() {
      let visibles = 0;
      const actif = onglets.find(o => o.classList.contains('onglet-actif'));
      lignes.forEach(ligne => {
        let visible = controles.every(c => {
          if (c.dataset.filtre === 'texte') {
            return normaliser(ligne.dataset.texte || ligne.textContent).includes(normaliser(c.value.trim()));
          }
          return c.value === 'all' || ligne.dataset[c.dataset.filtre] === c.value;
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

  // --- Pagination des indicateurs de l'accueil -------------------------------
  tous('[data-kpi]').forEach(zone => {
    const boutons = tous('[data-kpi-aller]', zone);
    boutons.forEach(bouton => bouton.addEventListener('click', () => {
      const page = bouton.dataset.kpiAller;
      tous('[data-kpi-page]', zone).forEach(p => afficher(p, p.dataset.kpiPage === page, 'grid'));
      boutons.forEach(b => {
        b.classList.toggle('onglet-actif', b === bouton);
        b.setAttribute('aria-current', b === bouton ? 'page' : 'false');
      });
      zone.querySelector('[data-kpi-statut]').textContent =
        page === '1' ? 'Indicateurs 1–3 sur 6 · Page 1 sur 2' : 'Indicateurs 4–6 sur 6 · Page 2 sur 2';
    }));
  });

  // --- Afficher / masquer le mot de passe ------------------------------------
  tous('[data-voir-mot-de-passe]').forEach(bouton => bouton.addEventListener('click', () => {
    const champ = document.getElementById(bouton.dataset.voirMotDePasse);
    const masque = champ.type === 'password';
    champ.type = masque ? 'text' : 'password';
    bouton.querySelector('span').textContent = masque ? 'visibility_off' : 'visibility';
  }));
})();
