import sys
import gurobipy as gp
from gurobipy import GRB


##--- Le but de ce projet et du Hascode 2017 est d'avec un nombre données d'endpoints, de caches et de videos,
##--- de minimiser quelle vidéo est à mettre dans les caches afin de minimiser le temps moyen d'attente.


##--- Pour ce faire, trois fonctions ont été implémentées afin de résoudre ce problème d'optimisation via Gurobipy.



##---- Cette fonction permet de traduire, convertir et structurer les fichiers .in fournit.
##---- On réalise un print de controle afin de voir le nombre de videos, caches et nombre de requetes du fichier d'input.
def parse_dataset(file_path):

    data = {}
    
    try:
        with open(file_path, 'r') as file:

            header = file.readline().split()
            if not header: return None
            
            num_videos, num_endpoints, num_requests, num_caches, cache_capacity = map(int, header)
            
            #Paramètres
            data['params'] = {
                'V': num_videos, 'E': num_endpoints, 
                'R': num_requests, 'C': num_caches, 
                'Cap': cache_capacity
            }
            
            #Print de controle pour l'utilisateur
            print(f"Stats: {num_videos} videos, {num_caches} caches, {num_requests} requests.")


            data['video_sizes'] = list(map(int, file.readline().split()))

            #Lecture des endpoints         
            endpoints = []
            for _ in range(num_endpoints):
                ep_line = file.readline().split()
                latency_dc = int(ep_line[0])
                num_connected_caches = int(ep_line[1])
                
                connections = {}
                for _ in range(num_connected_caches):
                    cache_line = file.readline().split()
                    c_id, c_lat = int(cache_line[0]), int(cache_line[1])
                    connections[c_id] = c_lat
                
                endpoints.append({'dc_latency': latency_dc, 'cache_links': connections})
            data['endpoints'] = endpoints

            #Lecture des requetes
            requests = []
            for _ in range(num_requests):
                r_line = file.readline().split()
                vid_id, ep_id, count = int(r_line[0]), int(r_line[1]), int(r_line[2])
                requests.append({'vid': vid_id, 'ep': ep_id, 'count': count})
            data['requests'] = requests

    except IOError as err:
        print(f"File Error: {err}")
        return None

    return data


#---- Fonction principale du projet.
#--- Définition des variables de controle, des contraintes du modèle.

def run_optimization(data):
    params = data['params']
    V, C, Cap = params['V'], params['C'], params['Cap']
    reqs = data['requests']
    eps = data['endpoints']
    sizes = data['video_sizes']

    try:
        #Environnement guropiby
        with gp.Env(empty=True) as env:
            env.setParam("LogToConsole", 1)
            env.start()
            
            with gp.Model("video_caching_optimizer", env=env) as model:
                
                #Paramètres ajustables, utilisation du gap demandé en consigne du projet + temps limite 
                model.Params.MIPGap = 0.005 
                model.Params.TimeLimit = 1500
                
                
                
                placement = model.addVars(V, C, vtype=GRB.BINARY, name="placement")

                
                valid_routes = []
                potential_gains = {}


                for r_id, req in enumerate(reqs):
                    ep_data = eps[req['ep']]
                    dc_lat = ep_data['dc_latency']
                    
                    for c_id, cache_lat in ep_data['cache_links'].items():
                        #Si le cache est plus lent que le datacenter , alors on ne l'utilise pas
                        if cache_lat < dc_lat:
                            route_key = (r_id, c_id)
                            valid_routes.append(route_key)
                            #Calcul du gain pour chacune des "routes" possibles.
                            saved_latency = (dc_lat - cache_lat) * req['count']
                            potential_gains[route_key] = saved_latency


                routing = model.addVars(valid_routes, vtype=GRB.BINARY, name="routing")
                model.update()

                
                #Contrainte numero 1 : contrainte de capacité des caches
                for c in range(C):
                    model.addConstr(
                        gp.quicksum(sizes[v] * placement[v, c] for v in range(V)) <= Cap,
                        name=f"Cap_C{c}"
                    )

                #Contrainte numero 2 : Chaque requete est servie par au plus un seul cache
                for r in range(params['R']):
                    options = routing.select(r, '*')
                    if options:
                        model.addConstr(gp.quicksum(options) <= 1, name=f"Unique_R{r}")

                #Contrainte numero 3: Une requete ne peut etre routée vers un serveur cache que si et seulemet si la vidéo demandée est stockée
                for (r, c) in valid_routes:
                    target_video = reqs[r]['vid']
                    model.addConstr(routing[r, c] <= placement[target_video, c], name=f"Link_{r}_{c}")

                #--- Fonction objective : Maximiser le gain potentiel
                total_savings = gp.quicksum(potential_gains[pair] * routing[pair] for pair in valid_routes)
                model.setObjective(total_savings, GRB.MAXIMIZE)

                
                print("    Generating MPS file...")
                model.write("videos.mps")
                model.optimize()

                #Exportation des résultats
                if model.SolCount > 0:
                    export_solution(model, placement, V, C)
                else:
                    print("No feasible solution found.")

    except gp.GurobiError as e:
        print(f"Gurobi Exception: {e}")
        
        
#--- Fonction permettant d'exporter les solutions trouvées en créeant les fichiers demandés.
def export_solution(model, placement_vars, num_videos, num_caches):
    final_score = int(model.ObjVal)
    gap_percent = model.MIPGap * 100
    
    #Affichage des résultats dans la console
    print(f"\n Best Score: {final_score}")
    print(f"Optimality Gap: {gap_percent:.3f}%")
    
    #Nom du fichier d'output
    output_filename = "videos.out"

    with open(output_filename, "w") as out:
        results_lines = []
        active_caches_count = 0
        
        for c in range(num_caches):
            stored_videos = [str(v) for v in range(num_videos) if placement_vars[v, c].X > 0.5]
            
            if stored_videos:
                active_caches_count += 1
                line_str = f"{c} {' '.join(stored_videos)}"
                results_lines.append(line_str)
        
        out.write(f"{active_caches_count}\n")
        out.write("\n".join(results_lines))
        out.write("\n") 
        
    print(" /!\ Export terminé.")

if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("Usage: python videos.py <path_to_input_file>")
        sys.exit(1)
    
    dataset = parse_dataset(sys.argv[1])
    if dataset:
        run_optimization(dataset)