"""Read-only visual recognition, explicit printing choices and photo lifetime in the scanner."""
import unittest

from decklab.tests import test_collection_scan_ui as scan_ui


VISUAL = """
  const cardName = 'Sol Ring';
  const jpeg = 'ZmFrZS1zY2FuLWltYWdl';
  const corners = [[0.1,0.2],[0.8,0.2],[0.8,0.9],[0.1,0.9]];
  const vision = {ok:true, space:'home', read:null, proposals:[],
    visual:{names:[cardName], confidence:'strong', corners}, message:'Check the illustration match.'};
  const flags = {available:true, printing_review:true};
  const intake = () => openScanSheet(draw({scan:flags}));
  const audit = mode => {
    as('matt', MAY.admin);
    return openAuditScan({mode, scan:flags, space:'home', title:'Audit these cards', instructions:'Scan each copy.',
      rows:[], current:()=>true, finish:()=>{}});
  };
  colScanShrink = async () => jpeg;
  const printed = proposal(cardName, 'c17', '222', 'visual', {canonical_name:cardName, finishes:['nonfoil','foil'],
    finish:'', language:''});
  const ranked = {ok:true, space:'home', name:cardName, proposals:[printed], compared:2,total:7,
    message:'Compared 2 of 7 printing references.'};
  const manual = {name:cardName, printings:[{set:'c21', collector_number:'263', finishes:['nonfoil']}]};
  function matchingButton(root, words) {
    const node = root.querySelectorAll('button').find(b => b.textContent.includes(words));
    assert(node, 'Missing button for ' + words + ': ' + root.textContent);
    return node;
  }
"""


@unittest.skipUnless(scan_ui.NODE, "Node.js isn't installed")
class ScanVisualUiTests(unittest.TestCase):
    def run_js(self, scenario):
        scan_ui.CollectionScanUiTests.run_js(self, VISUAL + scenario)

    def test_visual_name_requires_a_click_and_counts_only_the_name_in_a_deck(self):
        self.run_js("""
          const ctx = audit('deck'), calls = [];
          apiWrite = async path => { calls.push(path); return vision; };
          await shoot(ctx);
          same(ctx.pending, []); assert.equal(ctx.unsure.length, 1);
          assert(!JSON.stringify(ctx.unsure).includes(jpeg));
          assert(!ctx.feedback.element.textContent.includes('Scan failed'));
          const choose = matchingButton(ctx.result, cardName);
          choose.click(); choose.click();
          same(ctx.pending, [{name:cardName, quantity:1}]);
          same(ctx.unsure, []);
          same(calls, ['/api/collection/scan']);
        """)

    def test_visual_name_requires_an_actual_printing_and_preserves_manual_lookup(self):
        self.run_js("""
          const ctx = intake();
          const lookups = [], calls = [];
          ctx.defaults.finish = 'nonfoil';
          api = async path => {
            lookups.push(path);
            return {name:cardName, printings:[{...manual.printings[0], finishes:['nonfoil','foil']}]};
          };
          apiWrite = async path => { calls.push(path); return vision; };
          await shoot(ctx);
          same(ctx.pending, []);
          matchingButton(ctx.result, cardName).click(); await flush();
          same(ctx.pending, []); assert.equal(ctx.unsure.length, 1);
          const finishChoices = ctx.result.querySelectorAll('.col-scan-pick').map(b=>b.textContent);
          assert(finishChoices.some(text=>text.includes('Non-foil')), finishChoices);
          matchingButton(ctx.result, 'Foil').click();
          same(ctx.pending.map(p=>[p.name,p.set,p.collector_number,p.finish,p.quantity]),
            [[cardName,'c21','263','foil',1]]);
          same(ctx.unsure, []);
          same(lookups, ['/api/printings?name=Sol%20Ring']);
          same(calls, ['/api/collection/scan']);
          assert(!colScanCsv(ctx.pending).includes(jpeg));
        """)

    def test_verified_ocr_keeps_its_printing_even_if_artwork_offers_another_name(self):
        self.run_js("""
          const ctx = intake();
          apiWrite = async () => ({...ELVES, visual:vision.visual,
            read:{name:'Llanowar Elves', name_exact:true, sets:['FDN'], numbers:['227']}});
          await shoot(ctx);
          same(ctx.pending.map(p=>[p.name,p.set,p.collector_number,p.quantity]),
            [['Llanowar Elves','fdn','227',1]]);
          same(ctx.unsure, []);
        """)

    def test_printing_comparison_requires_an_explicit_printing_and_finish_for_a_deck_copy(self):
        self.run_js("""
          const ctx = audit('deck'), calls = [];
          apiWrite = async (path, body) => {
            calls.push([path, body]);
            return path === '/api/collection/scan' ? vision : ranked;
          };
          await shoot(ctx);
          matchingButton(ctx.result, cardName).click();
          button(ctx.result, 'Compare printings with photo').click(); await flush();
          same(calls.map(c=>c[0]), ['/api/collection/scan','/api/collection/scan/printings']);
          const request = calls[1][1];
          same([request.name,request.space,request.audit,request.photo,request.corners],
            [cardName,'home',true,jpeg,corners]);
          same(ctx.pending, [{name:cardName, quantity:1}]);
          assert(ctx.result.textContent.includes(ranked.message));
          const foil = ctx.result.querySelectorAll('button').find(node =>
            node.textContent === 'Foil' || node.getAttribute('aria-label')?.endsWith(' Foil'));
          assert(foil, ctx.result.textContent); foil.click(); foil.click();
          same(ctx.pending.map(p=>[p.name,p.quantity,p.printingSuggestions]), [[cardName,1,[
            {set:'c17',collector_number:'222',finish:'foil',quantity:1}]]]);
          assert(!JSON.stringify(ctx.pending).includes(jpeg));
        """)

    def test_late_printing_suggestion_cannot_reach_another_collection(self):
        self.run_js("""
          const ctx = audit('deck');
          let respond;
          apiWrite = async path => path === '/api/collection/scan'
            ? vision : new Promise(resolve => {respond=resolve;});
          await shoot(ctx);
          matchingButton(ctx.result, cardName).click();
          button(ctx.result, 'Compare printings with photo').click(); await flush();
          assert(respond);
          as('user2', MAY.user2);
          respond(ranked); await flush();
          assert(!ctx.result.textContent.includes('C17 222'));
          same(ctx.pending, [{name:cardName, quantity:1}]);
          ctx.sheet.close();
          assert(!ctx.reviewFrame);
        """)

    def test_empty_visual_comparison_leaves_the_catalogue_printing_available(self):
        self.run_js("""
          const ctx = audit('section'), requests = [];
          api = async () => manual;
          apiWrite = async (path, body) => {
            requests.push([path,body.audit]);
            return path === '/api/collection/scan' ? vision : {...ranked, proposals:[],compared:0,
              message:'No reference pictures are available.'};
          };
          await shoot(ctx);
          matchingButton(ctx.result, cardName).click(); await flush();
          button(ctx.result, 'Compare printings with photo').click(); await flush();
          same(ctx.pending, []); assert.equal(ctx.unsure.length, 1);
          assert(ctx.sheet.body.textContent.includes('No reference pictures are available.'));
          matchingButton(ctx.result, 'C21 263').click();
          same(ctx.pending.map(c=>[c.name,c.set,c.collector_number,c.finish]), [[cardName,'c21','263','nonfoil']]);
          same(requests,[['/api/collection/scan',true],['/api/collection/scan/printings',true]]);
        """)

    def test_starting_the_next_scan_retires_the_previous_copys_photo(self):
        self.run_js("""
          const ctx = audit('deck'), calls = [];
          apiWrite = async (path, body) => {
            calls.push(path);
            return body.photo === jpeg ? vision : ELVES;
          };
          await shoot(ctx);
          matchingButton(ctx.result, cardName).click();
          const retired = button(ctx.result, 'Compare printings with photo');
          assert(retired);
          colScanShrink = async () => 'next-photo';
          await shoot(ctx);
          retired.click(); await flush();
          same(calls, ['/api/collection/scan','/api/collection/scan']);
          same(ctx.pending.map(c=>c.name), [cardName, 'Llanowar Elves']);
          assert(!ctx.reviewFrame || ctx.reviewFrame.photo !== jpeg);
        """)

    def test_hiding_the_sheet_releases_the_image_and_keeps_the_name(self):
        self.run_js("""
          const ctx = audit('deck'), calls = [];
          apiWrite = async path => { calls.push(path); return vision; };
          await shoot(ctx); matchingButton(ctx.result, cardName).click();
          const compare = button(ctx.result, 'Compare printings with photo');
          assert(compare);
          document.hidden = true; document.fire('visibilitychange');
          document.hidden = false; document.fire('visibilitychange');
          assert(!ctx.reviewFrame);
          compare.click(); await flush();
          same(calls, ['/api/collection/scan']);
          same(ctx.pending,[{name:cardName,quantity:1}]);
        """)

    def test_backgrounded_upload_cannot_restore_its_photo_after_return(self):
        self.run_js("""
          const ctx = intake();
          let complete;
          apiWrite = () => new Promise(resolve => {complete=resolve;});
          await shoot(ctx);
          document.hidden=true; document.fire('visibilitychange');
          document.hidden=false; document.fire('visibilitychange');
          complete(vision); await flush();
          assert(!ctx.reviewFrame);
          assert.equal(ctx.unsure.length,1);
          assert(matchingButton(ctx.result,cardName));
        """)

    def test_whole_card_retry_keeps_the_fuzzy_name_and_new_art_candidate_for_review(self):
        self.run_js("""
          const ctx = audit('deck'), calls = [], fuzzy = 'Winter Orb';
          const weak = {ok:true,space:'home',read:{name:fuzzy,name_exact:false},
            proposals:[proposal(fuzzy,'5ed','411','name')]};
          colScanRetryPhoto = async () => 'whole-retry';
          apiWrite = async (path,body) => {
            calls.push([path,body]);
            return path.endsWith('/printings') ? ranked : body.photo === jpeg ? weak : vision;
          };
          await shoot(ctx);
          const first = ctx.unsure[0];
          same(ctx.pending, []); assert(!first.footer);
          await retryAuditPhoto(ctx,first,false);
          same(ctx.pending, []); assert.equal(ctx.unsure.length,1); assert.equal(ctx.unsure[0].id,first.id);
          assert(matchingButton(ctx.result,fuzzy)); matchingButton(ctx.result,cardName).click();
          same(ctx.pending,[{name:cardName,quantity:1}]);
          button(ctx.result,'Compare printings with photo').click(); await flush();
          same(calls.map(([path,body]) => [path,body.photo]), [
            ['/api/collection/scan',jpeg],['/api/collection/scan','whole-retry'],
            ['/api/collection/scan/printings','whole-retry']]);
          same(calls[2][1].corners,corners);
        """)

    def test_retrying_an_earlier_counted_name_restores_its_own_printing_comparison(self):
        self.run_js("""
          const ctx = audit('deck'), calls = [];
          const counted = {ok:true,space:'home',read:{name:cardName,name_exact:true,numbers:['222'],foil:true},
            proposals:[{...printed,how:'name'}]};
          const other = {...ELVES,read:{name:'Llanowar Elves',name_exact:true,sets:['FDN'],numbers:['227']},
            proposals:[{...ELVES.proposals[0],finishes:['nonfoil']}]};
          apiWrite = async (path,body) => {
            calls.push([path,body.photo,body.name]);
            if (path.endsWith('/printings')) return ranked;
            if (body.photo === jpeg) return counted;
            return body.photo === 'second-copy' ? other : vision;
          };
          await shoot(ctx);
          const row = ctx.pending[0], entry = ctx.retryCopies.get(row)[0];
          same(entry.footer,{name:cardName,number:'222',foil:true});
          colScanShrink = async () => 'second-copy'; await shoot(ctx);
          colScanRetryPhoto = async () => 'new-photo-of-first-copy';
          await retryAuditPhoto(ctx,entry,false);
          same(ctx.pending.map(c=>[c.name,c.quantity]),[[cardName,1],['Llanowar Elves',1]]);
          same(entry.footer,{name:cardName,number:'222',foil:true});
          assert(!row.printingSuggestions);
          const compare = button(ctx.result,'Compare printings with photo');
          assert(compare, ctx.message.textContent + ' ' + ctx.result.textContent);
          compare.click(); await flush();
          same(calls.at(-1),['/api/collection/scan/printings','new-photo-of-first-copy',cardName]);
          assert(!row.printingSuggestions);
        """)

    def test_different_or_late_visual_retry_cannot_attach_an_unrelated_photo(self):
        self.run_js("""
          const ctx = audit('deck');
          const known = {ok:true,space:'home',read:{name:cardName,name_exact:true,sets:['C17']},
            proposals:[{...printed,how:'name'}]};
          let finishRetry;
          apiWrite = async (_path,body) => {
            if (body.photo === jpeg) return known;
            if (body.photo === 'another-card') return {...vision,visual:{...vision.visual,names:['Forest']}};
            return new Promise(resolve => {finishRetry = resolve;});
          };
          await shoot(ctx);
          const row = ctx.pending[0], entry = ctx.retryCopies.get(row)[0];
          colScanRetryPhoto = async () => 'another-card';
          await retryAuditPhoto(ctx,entry,false);
          assert(ctx.reviewFrame?.photo !== 'another-card');
          same(ctx.pending,[{name:cardName,quantity:1}]); same(entry.footer,{name:cardName,set:'C17'});
          colScanRetryPhoto = async () => 'late-retry';
          const delayed = retryAuditPhoto(ctx,entry,false); await flush(); assert(finishRetry);
          as('user2',MAY.user2);
          finishRetry(vision); await delayed;
          assert(ctx.reviewFrame?.photo !== 'late-retry');
          same(ctx.pending,[{name:cardName,quantity:1}]); same(entry.footer,{name:cardName,set:'C17'});
        """)
