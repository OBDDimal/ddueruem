import preprocessing
from formats import CNF

from svo import SVO, svo
from .misc import Random, Rank
from .dimagic import Mince


def compute_cog(clause, var2index):

    cog = sum([var2index[abs(x)] for x in clause])

    return cog / len(clause)


class Force(SVO):

    @classmethod
    def run(
        cls,
        *args,
        order=None,
        only=None,
        append_remaining=True,
        weighted_clauses=None,
        weighted_weight=1,
        **kwargs,
    ):

        _, clauses, nv = svo.args_triage(*args)

        if order is None:
            order = Random.run(clauses, nv)

        cache = set()

        while True:
            cogs_vc = [0] * (nv + 1)
            cogs_vn = [0] * (nv + 1)
            var2index = [0] * (nv + 1)

            for i, var in enumerate(order):
                var2index[var] = i

            for i, clause in enumerate(clauses):

                weight = 1
                if weighted_clauses and clause in weighted_clauses:
                    weight = weighted_weight

                cog = compute_cog(clause, var2index)

                for x in clause:
                    if not only or x in only:
                        cogs_vc[abs(x)] += cog * weight
                        cogs_vn[abs(x)] += weight

            tlocs = []
            order = []
            rem = []
            for i in range(1, nv + 1):

                center = cogs_vc[i]
                n = cogs_vn[i]

                if n > 0:
                    tlocs.append((i, center / n))
                else:
                    rem.append(i)

            tlocs = sorted(tlocs, key=lambda x: x[1])

            order = [x[0] for x in tlocs]
            if rem and append_remaining:
                if only:
                    rem = [x for x in rem if x in only]

                if rem:
                    order = order + rem

            hsh = hash(str(order))
            if hsh in cache:
                break

            cache.add(hsh)

        return order


class ForceXG(SVO):
    """Force on groups: variables of alternative groups / xors that are
    already known to the CNF (cnf.alternative_groups) are kept together,
    ordering the groups as units. Overlapping groups are merged together, as
    this is for ordering only."""

    @classmethod
    def run(
        cls,
        *args,
        constants=None,
        use_rank = True,
        **kwargs,
    ):

        cnf, _, _ = svo.args_triage(*args)

        if constants is None:
            # only what the CNF states itself (e.g. after bb / duepre), no
            # solving here
            constants = {abs(clause[0]) for clause in cnf.clauses if len(clause) == 1}

        clauses_plain = []
        for clause in cnf.clauses:
            clause = [x for x in clause if abs(x) not in constants]

            if clause:
                clauses_plain.append(clause)

        # the alternative groups (children only, the parent is part of the
        # clauses) are clustered. xors have no clauses left for Force to see,
        # so they are edges (twice, as for the 2 binary clauses of a 2-ary
        # xor), but not clustered - ignoring or clustering them is much worse
        groups_raw = [
            [x for x in group if x not in constants]
            for group in cnf.alternative_groups
        ]

        for xor in cnf.xors:
            variables = [abs(x) for x in xor if abs(x) not in constants]

            if len(variables) > 1:
                clauses_plain.extend([variables, variables])

        grouped_variables, groups = preprocessing.merge_alt_groups(
            [group for group in groups_raw if group]
        )

        var2group = dict()
        group_orders = []

    
        order = []
        if use_rank:
            order = Rank.run(clauses_plain, cnf.nv)

        order = Force.run(clauses_plain, cnf.nv, order=order)

        position = {var: pos for pos, var in enumerate(order)}

        for i, group in enumerate(groups):
            for x in group:
                var2group[abs(x)] = i + 1

            group_orders.append(sorted(group, key=lambda x: position.get(x, len(position))))

        new2old = dict()
        j = 1
        for i in range(1, cnf.nv + 1):
            if i in grouped_variables or i in constants:
                continue

            var2group[i] = len(groups) + j
            new2old[len(groups) + j] = i
            j += 1

        pseudo_clauses = []
        for clause in clauses_plain:
            clean = [var2group[abs(x)] for x in clause if abs(x) not in constants]

            if clean:
                pseudo_clauses.append(set(clean))

        order = []
        if use_rank:
            order = Rank.run(pseudo_clauses, max(var2group.values()))

        order = Force.run(pseudo_clauses, max(set(var2group.values())), order=order)

        order_full = []

        for u in order:
            if u <= len(groups):
                order_full.append(group_orders[u - 1])
            else:
                order_full.append([new2old[u]])

        order_full.append(sorted(constants))
        order_full = sum(order_full, [])

        return order_full


class DetForce(SVO):
    @classmethod
    def run(cls, *args, order=None, **kwargs):

        if order is None:
            order = []

        return Force.run(*args, order=[], **kwargs)


class ForceBest(SVO):
    @classmethod
    def run(cls, cnf, n, *args, **kwargs):

        order_best = None
        span_best = None

            
        spans = []
        for i in range(n):

            if i >= 5 and sum(spans) / len(spans) > 1.05 * span_best:
                print("break")
                break

            if i == 0:
                order = DetForce.run(cnf)
            else:
                order = Force.run(cnf, *args, **kwargs)

            span = svo.compute_span(cnf.clauses, order)

            spans.append(span)

            print(span, span_best)
            if order_best is None or span < span_best:
                order_best = order
                span_best = span

        return order_best


SVO.register_plugin(Force)
SVO.register_plugin(DetForce)
SVO.register_plugin(ForceXG)
