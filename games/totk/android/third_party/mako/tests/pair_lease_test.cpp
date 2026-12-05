#include "pair_lease.h"
#include <cstdio>
#include <stdexcept>

static void require(bool ok,const char *why) { if (!ok) throw std::runtime_error(why); }
int main() {
    try {
        totk_mako_pair_lease p{};
        require(!totk_mako_pair_begin(&p,0,2),"zero capture admitted");
        require(!totk_mako_pair_begin(&p,2,2),"same capture admitted");
        require(!totk_mako_pair_begin(&p,3,2),"reversed captured endpoints admitted");
        require(totk_mako_pair_begin(&p,1,2),"pair begin");
        require(totk_mako_pair_recorded(&p,0),"first child");
        require(!totk_mako_pair_recorded(&p,0),"duplicate output");
        require(!totk_mako_pair_submitted(&p,0,0),"zero final ticket");
        require(totk_mako_pair_submitted(&p,0,20),"covering submit");
        require(!totk_mako_pair_submitted(&p,0,21),"replaced covering submit");
        require(!totk_mako_pair_retired(&p,0,19),"model-only ticket retired downstream reader");
        require(totk_mako_pair_retired(&p,0,20),"exact covering retirement");
        require(!totk_mako_pair_idle(&p),"fast first completion stole producer lease");
        require(!totk_mako_pair_begin(&p,2,3),"rebind while issuing siblings");
        for (unsigned i=1;i<3;i++) {
            require(totk_mako_pair_recorded(&p,i),"later child");
            require(totk_mako_pair_submitted(&p,i,20+i),"later covering submit");
        }
        require(!totk_mako_pair_recorded(&p,3) && !p.poisoned,"fourth child must soft refuse");
        totk_mako_pair_end(&p); totk_mako_pair_end(&p);
        require(!totk_mako_pair_idle(&p),"producer end dropped readers");
        require(totk_mako_pair_retired(&p,1,21),"second retirement");
        require(!totk_mako_pair_begin(&p,3,4),"last old reader was still pending");
        require(totk_mako_pair_retired(&p,2,22) && totk_mako_pair_idle(&p),"last reader retirement");
        require(!totk_mako_pair_retired(&p,2,22),"duplicate retirement");
        require(totk_mako_pair_begin(&p,3,4),"fresh captured contents on reusable images");
        require(!totk_mako_pair_matches(&p,1,2) && totk_mako_pair_matches(&p,3,4),"capture serial identity");
        require(totk_mako_pair_recorded(&p,0) && totk_mako_pair_submitted(&p,0,30),"earlier submitted child");
        require(totk_mako_pair_recorded(&p,1),"recorded unsent child");
        require(!totk_mako_pair_abandon(&p,0),"abandoned queued work");
        require(totk_mako_pair_abandon(&p,1),"abandon unsent commands");
        require(p.poisoned && !totk_mako_pair_idle(&p),"abandon released earlier reader");
        require(totk_mako_pair_retired(&p,0,30) && totk_mako_pair_idle(&p),"earlier reader drained");
        require(!totk_mako_pair_begin(&p,5,6),"poisoned layouts reused without retiring runtime");
        std::puts("PASS: capture identity, producer lease, all covering readers, bounded siblings, abandoned recording");
        return 0;
    } catch (const std::exception& e) { std::fprintf(stderr,"%s\n",e.what()); return 1; }
}
